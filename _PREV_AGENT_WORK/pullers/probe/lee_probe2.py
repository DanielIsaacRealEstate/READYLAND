import asyncio, os, sys, json, types
sys.path.insert(0, r"C:\Users\Owner\Desktop\LEE PROBATE")
import lee_matrix_pull as L
OUT = os.path.join(os.environ["TEMP"], "lee_probe"); os.makedirs(OUT, exist_ok=True)
PARTY = '''(() => {
  const f = [...document.querySelectorAll('form')].find(x => x.action.indexOf('SearchByPartyName') >= 0);
  const set = (id, v) => { const e = document.getElementById(id); if (e) { e.value = v; if (window.jQuery) jQuery(e).trigger('change'); } };
  set('byPartyName_FirstName', 'Barbara'); set('byPartyName_LastName', 'Freed');
  f.querySelector('button[name=searchButton]').click(); return 'ok';
})()'''
CASE = '''(() => {
  const f = [...document.querySelectorAll('form')].find(x => x.action.indexOf('SearchByCaseNumber') >= 0);
  document.getElementById('byCaseNumber_CaseNumber').value = '26CP647';
  f.querySelector('button[name=searchButton]').click(); return 'ok';
})()'''
async def main():
    args = types.SimpleNamespace(show=False)
    creds = json.load(open(L.CFG, encoding="utf-8"))
    prof = os.path.join(os.environ["LOCALAPPDATA"], "LEE_PROBATE", "_profile")
    s = L.Session(args, creds, prof, OUT)
    page = await s.open()
    for tag, js in (("party", PARTY), ("case", CASE)):
        await L.get(page, L.BASE + "/", OUT); await page.sleep(3)
        await L.human(page)
        print(tag, await page.evaluate(js))
        await page.sleep(8)
        h = await page.get_content()
        open(os.path.join(OUT, tag + ".html"), "w", encoding="utf-8").write(h)
        print(tag, len(h), page.url)
    await s.close()
asyncio.run(main())
