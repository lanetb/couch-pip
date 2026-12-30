"""Exercise live aspect changes on one HTTP connection in Chromium."""
import asyncio, io, os, shutil, subprocess
from unittest.mock import patch
from PIL import Image
from playwright.async_api import async_playwright
import mirror

async def check():
    js = subprocess.check_output(["node_modules/.bin/esbuild","src/fit.ts","--bundle","--global-name=geom"],text=True)
    r=mirror.Receiver()
    with patch.object(mirror,"command",return_value=["sleep","60"]):
        status=await r.start(False)
    _,writer=await asyncio.open_connection("127.0.0.1",r.servers[0].sockets[0].getsockname()[1])
    try:
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or shutil.which("chromium"),args=["--no-sandbox"])
            page=await browser.new_page()
            await page.add_script_tag(content=js)
            await page.evaluate("""url=>{
                const img=document.createElement("img");
                img.crossOrigin="anonymous";
                document.body.append(img);
                img.src=url;
                window.historyFit=[];
                geom.watchFit(img,true,f=>{window.current=f;historyFit.push(f)});
            }""",status["url"])
            for W,H,w,h in [(1280,720,332,720),(1280,720,1280,590),(1280,720,332,720),
                            (720,1560,720,1560),(1560,720,1560,720),(720,1560,720,1560)]:
                buf=io.BytesIO()
                frame=Image.new("RGB",(W,H))
                frame.paste("#369ace",((W-w)//2,(H-h)//2,(W+w)//2,(H+h)//2))
                frame.save(buf,"JPEG")
                for _ in range(9):
                    writer.write(buf.getvalue())
                    await writer.drain()
                    await asyncio.sleep(.08)
                f=await page.evaluate("window.current")
                print(W,H,w,h,f)
                assert f and abs(f['ratio']/(w/h)-1)<.035
                assert len(r.clients)==2
            assert await page.evaluate("""()=>{
                for(const ratio of [.46,2.17,1.78]){
                  const s=geom.fittedSize(ratio,1600,1000,540);
                  if(Math.max(s.width,s.height)!==540 || Math.abs(s.width/s.height-ratio)>.01) return false;
                  const big=geom.fittedSize(ratio,1600,1000);
                  if(big.width>1600||big.height>1000) return false;
                }
                return true;
            }""")
            await browser.close()
    finally:
        writer.close()
        await r.stop()
asyncio.run(check())
