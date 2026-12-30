"""Linux integration check with real GStreamer and Chromium, no iPhone required."""
import asyncio
import ctypes as C
import shutil, os
from unittest.mock import patch
from playwright.async_api import async_playwright
import mirror
import main

async def check():
    plugin = main.Plugin()
    await plugin._main()
    with patch.object(main._mirror, "command", return_value=["sleep","30"]):
        status = await plugin.air_start(False)
        assert status["running"]
        assert status == await plugin.air_start(False)
    r = plugin.receiver
    source, web = [s.sockets[0].getsockname()[1] for s in r.servers]
    read, write = await asyncio.open_connection("127.0.0.1",web)
    write.write(b"GET / HTTP/1.1\r\n\r\n")
    assert b"404" in await read.read()
    write.close()
    gst = C.CDLL("libgstreamer-1.0.so.0")
    gst.gst_init(None,None)
    gst.gst_parse_launch.restype=C.c_void_p
    gst.gst_element_set_state.argtypes=[C.c_void_p,C.c_int]
    pipeline = "videotestsrc is-live=true pattern=ball ! video/x-raw,width=320,height=180,framerate=15/1 ! videoconvert ! videoscale ! " + mirror.sink(source).replace("queue ","queue name=queue_h264 ") + " sync=true"
    error=C.c_void_p()
    pipe=gst.gst_parse_launch(pipeline.encode(),C.byref(error))
    assert pipe and not error.value
    try:
        assert gst.gst_element_set_state(pipe,4)
        async with async_playwright() as p:
            browser=await p.chromium.launch(executable_path=os.getenv("CHROMIUM") or shutil.which("chromium"),args=["--no-sandbox"])
            page=await browser.new_page()
            await page.evaluate('src=>{let img=document.createElement("img");document.body.append(img);img.src=src}',status["url"])
            await page.wait_for_function('document.images[0].naturalWidth===320',timeout=5000)
            before=await page.screenshot()
            await asyncio.sleep(.32)
            assert before != await page.screenshot()
            assert (await plugin.air_status())["live"]
            await browser.close()
    finally:
        gst.gst_element_set_state(pipe,1)
        await plugin._unload()
    assert not r.status()["running"] and not r.servers
    print("PASS: generated moving video, token rejection, lifecycle and cleanup")
if __name__=="__main__":
    asyncio.run(check())
