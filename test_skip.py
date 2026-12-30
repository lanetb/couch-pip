"""Local Chromium fixtures only. No requests to YouTube."""
import asyncio, os, shutil
from playwright.async_api import async_playwright
import main

async def test():
    p=main.Plugin()
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'),args=['--no-sandbox'])
        page=await browser.new_page()
        html="""<div id="movie_player"><button class="ytp-skip-ad-button" onclick="window.hits++; this.hidden=true"><span>Skip</span></button></div>
        <script>window.hits=0</script>"""
        await page.route("**/*",lambda route:route.fulfill(content_type="text/html",body=html))
        await page.goto("https://www.youtube.com/watch?v=test")
        p._eval=page.evaluate
        async def config(auto):
            await p.set_options(False,False,"off",1,None,auto)
            await page.evaluate(p._helper_source())
        async def skip():
            r=await p.media("skip_youtube")
            assert r["ok"],r
            return r['result']
        await config(False)
        await page.wait_for_timeout(600)
        assert await page.evaluate("hits")==0
        assert await skip()=="Skip button pressed"
        assert await skip()=="No skippable ad right now"
        await page.evaluate("window.__cairLastSkip=-5000; window.b=document.querySelector('button');b.hidden=false;b.disabled=true")
        await config(True)
        await page.wait_for_timeout(620)
        assert await page.evaluate("hits")==1
        await page.evaluate("b.disabled=false;b.innerText='Skip in 3'")
        await page.wait_for_timeout(620)
        assert await page.evaluate("hits")==1
        await page.evaluate("b.innerText='Skip'; b.style.opacity='0'")
        await page.wait_for_timeout(620)
        assert await page.evaluate("hits")==1
        await page.evaluate("b.style.opacity='1'")
        await page.wait_for_function("hits===2",timeout=2000)
        await config(False)
        await page.evaluate("b.hidden=false; window.__cairLastSkip=-5000")
        await page.wait_for_timeout(650)
        assert await page.evaluate("hits")==2
        await page.goto("https://example.org/")
        await config(True)
        assert await skip()=="Open YouTube in Couch Air first"
        await page.wait_for_timeout(600)
        assert await page.evaluate("hits")==0
        await browser.close()
        print('PASS: manual, auto, countdown, disabled, hidden, switch off, other site')
asyncio.run(test())
