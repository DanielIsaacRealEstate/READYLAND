import asyncio, os, re, json
import zendriver as zd
O=r"C:\Users\Owner\or_recon\ps"; os.makedirs(O,exist_ok=True)
B="https://tarrant.tx.publicsearch.us"
async def main():
    br = await zd.start(headless=False, user_data_dir=O+"_prof")
    pg = await br.get(B+"/results?department=RP&limit=50&offset=0&recordedDateRange=20261201%2C20261204&searchOcrText=false&searchType=quickSearch&searchValue=lis%20pendens")
    for i in range(14):
        await pg.sleep(5)
        h = await pg.get_content()
        if "Just a moment" not in h: break
        print("cf wait", i)
    await pg.sleep(8)
    res = await pg.evaluate("JSON.stringify(performance.getEntriesByType('resource').map(e=>e.name).filter(n=>n.indexOf('publicsearch')>=0 && !/\.(js|css|png|svg|woff2?|ico)/.test(n)))")
    print("RES", res)
    t = await pg.evaluate("document.body.innerText.slice(0,1200)"); print("TEXT", t)
    await br.stop()
asyncio.run(main())
