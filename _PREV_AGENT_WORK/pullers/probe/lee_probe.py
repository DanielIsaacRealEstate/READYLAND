import asyncio, os, sys, json, types
sys.path.insert(0, r"C:\Users\Owner\Desktop\LEE PROBATE")
import lee_matrix_pull as L
OUT = os.path.join(os.environ["TEMP"], "lee_probe"); os.makedirs(OUT, exist_ok=True)
async def main():
    args = types.SimpleNamespace(show=False)
    creds = json.load(open(L.CFG, encoding="utf-8"))
    prof = os.path.join(os.environ["LOCALAPPDATA"], "LEE_PROBATE", "_profile")
    s = L.Session(args, creds, prof, OUT)
    page = await s.open()
    html = await page.get_content()
    if "Log off" not in html:
        ok = await L.login(page, creds, OUT)
        print("login", ok)
    html = await L.get(page, L.BASE + "/", OUT)
    open(os.path.join(OUT, "home.html"), "w", encoding="utf-8").write(html)
    print("home len", len(html), "Log off" in html)
    await s.close()
asyncio.run(main())
