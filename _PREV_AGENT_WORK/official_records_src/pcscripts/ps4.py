import asyncio, os, re, json, glob
import zendriver as zd
O=r"C:\Users\Owner\or_recon\ps"; os.makedirs(O,exist_ok=True)
DL=O+r"\dl"; os.makedirs(DL,exist_ok=True)
B="https://tarrant.tx.publicsearch.us"
async def cf(pg):
    for i in range(14):
        await pg.sleep(4)
        h = await pg.get_content()
        if "Just a moment" not in h: return h
    return h
async def main():
    br = await zd.start(headless=False, user_data_dir=O+"_prof")
    pg = await br.get(B+"/doc/335121026")
    await cf(pg); await pg.sleep(6)
    d = await pg.evaluate("JSON.stringify(window.__data||{})")
    open(O+"/data.json","w",encoding="utf-8").write(d or "")
    print("DATA", (d or "")[:3000])
    await pg.set_download_path(DL)
    btns = await pg.evaluate("JSON.stringify([...document.querySelectorAll('button,a')].map(b=>b.innerText.trim()+'|'+(b.href||'')).filter(t=>/download/i.test(t)))"); print("BTNS", btns)
    await pg.evaluate("[...document.querySelectorAll('button,a')].find(b=>/Download \\(Free\\)/i.test(b.innerText)).click()")
    await pg.sleep(15)
    t = await pg.evaluate("document.body.innerText.slice(0,800)"); print("AFTER", t[:800])
    print("FILES", glob.glob(DL+"/*"))
    res = await pg.evaluate("JSON.stringify(performance.getEntriesByType('resource').map(e=>e.name).filter(n=>!/[.](js|css|svg|woff2?|ico|mjs)/.test(n) && n.indexOf('google')<0))"); print("RES", res)
    await br.stop()
asyncio.run(main())
