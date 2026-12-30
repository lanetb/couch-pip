"""Check GStreamer PCM -> relay -> pacat -> isolated PulseAudio monitor."""
import asyncio
from array import array
import json
import ctypes as C
import os
import subprocess
import tempfile, socket
from unittest.mock import patch
import mirror

async def check():
    r = mirror.Receiver()
    with patch.object(mirror, "command", return_value=["sleep","30"]):
        assert (await r.start(True))["running"]
    port = r.servers[2].sockets[0].getsockname()[1]
    gst = C.CDLL("libgstreamer-1.0.so.0")
    gst.gst_init(None,None)
    gst.gst_parse_launch.restype=C.c_void_p
    gst.gst_element_set_state.argtypes=[C.c_void_p,C.c_int]
    pipeline = "audiotestsrc is-live=true wave=sine volume=0.1 ! audioconvert ! audioresample ! volume name=volume ! level ! " + mirror.audio_sink(port) + " sync=true"
    err = C.c_void_p()
    pipe = gst.gst_parse_launch(pipeline.encode(), C.byref(err))
    assert pipe and not err.value
    monitor = await asyncio.create_subprocess_exec("pacat","--record","--raw","--device=airtest.monitor","--latency-msec=50",stdout=asyncio.subprocess.PIPE)
    try:
        assert gst.gst_element_set_state(pipe,4)
        async def detect():
            while True:
                packet=await monitor.stdout.readexactly(4096)
                if any(packet):
                    return
        await asyncio.wait_for(detect(),6)
        async def peak(level):
            r.set_volume(level)
            # Drain old buffers before measuring the new level.
            await monitor.stdout.readexactly(260000)
            samples = array("h", await monitor.stdout.readexactly(24000))
            return max(map(abs, samples))
        full, half, muted, restored = [await asyncio.wait_for(peak(n),3) for n in (100,50,0,100)]
        print("Measured peaks", full, half, muted, restored)
        assert full > 100 and abs(half/full-.5)<.03 and muted<5 and restored>=full*.98
        ident = "couch-air-test"
        other = gst.gst_parse_launch(b"audiotestsrc is-live=true ! pulsesink client-name=couch-air-test",None)
        assert other and gst.gst_element_set_state(other,4)
        task = asyncio.create_task(r._direct_volume(ident))
        try:
            await asyncio.sleep(.45)
            async def levels():
                rows = json.loads(await r._pactl("-f","json","list","sink-inputs"))
                return {row["properties"]["application.name"]: next(iter(row["volume"].values()))["value_percent"] for row in rows}
            before = await levels()
            r.set_volume(35)
            await asyncio.sleep(.45)
            after = await levels()
            print("Direct route isolation",before,after)
            assert after[ident]=="35%" and before["Couch Air"]==after["Couch Air"]
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            gst.gst_element_set_state(other,1)
            r.sound="SteamOS audio"
        print(r.status()["sound"])
        assert "signal" in r.status()["sound"]
    finally:
        gst.gst_element_set_state(pipe,1)
        await r.stop()
        if monitor.returncode is None:
            monitor.terminate()
        await monitor.communicate()
        await asyncio.sleep(.2)
        assert not r.players
    print("PASS: non-silent PCM captured at virtual output")

with tempfile.TemporaryDirectory() as d:
    env = dict(os.environ, XDG_RUNTIME_DIR=d, HOME=d)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = str(sock.getsockname()[1])
    os.environ["PULSE_SERVER"]="tcp:127.0.0.1:"+port
    cookie=d+"/cookie"
    with open(cookie,"wb") as f:
        f.write(os.urandom(256))
    os.environ["PULSE_COOKIE"]=cookie
    with subprocess.Popen(["pulseaudio","-n","--exit-idle-time=-1","--daemonize=no","--use-pid-file=no",
            "-L","module-native-protocol-tcp listen=127.0.0.1 port="+port+" auth-cookie="+cookie+"",
            "-L","module-null-sink sink_name=airtest"],env=env,stderr=subprocess.DEVNULL) as pa:
        try:
            asyncio.run(check())
        finally:
            pa.terminate()
