"""READYLAND engine: Lee County Clerk Matrix (matrix.leeclerk.org).

Modes (see manifest.json): range | name | number.
Reuses the proven zendriver/Akamai session logic from lee_matrix_pull.py and
adds party-name and case-number search, the READYLAND folder layout, the master
sheet and per-lead summaries. Read-only: login + search + document view only.
"""
import asyncio, json, os, re, sys, time, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
JOB_ROOT = None
for a, b in zip(sys.argv, sys.argv[1:]):
    if a == "--job":
        try:
            JOB_ROOT = json.load(open(b, encoding="utf-8-sig")).get("readyland_root")
        except Exception:
            pass
sys.path.insert(0, JOB_ROOT or os.path.dirname(os.path.dirname(HERE)))

if "--help" in sys.argv or "-h" in sys.argv:
    import zendriver  # noqa: F401  (preflight: import check only)
    print("lee_probate engine: python engine.py --job <job.json>")
    sys.exit(0)

import lee_matrix_pull as L
from core.job import Job, safe
from core.creds import CredsMissing
from core.fetch import Fetch
from core.safety import watchdog, GeoBlocked, Blocked, SiteChanged

TYPE_MAP = {  # UI choice -> (portal checkbox description, grid Type filter regex or None)
    "probate (all kinds)": ("probate", None),
    "summary administration": ("probate", r"summary"),
    "formal administration": ("probate", r"formal"),
    "guardianship": ("guardianship", None),
    "circuit civil": ("circuit civil", None),
    "county civil": ("county civil", None),
}

L.GRID_CAP = 450   # split a date window well before the portal's 500-row cap
ORIG = {k: getattr(L, k) for k in ("SEARCH_JS", "SEARCH_SUBMIT_JS", "CLICK_JS")}


def set_portal_types(boxes):
    """Point the date-search JS at the wanted case-type checkboxes."""
    arr = json.dumps(sorted(set(boxes)))
    hook = (".toLowerCase().replace(/^(.*)$/, (s) => (%s.indexOf(s) >= 0) ? 'probate' : 'x') === 'probate'"
            % arr)
    for k, v in ORIG.items():
        setattr(L, k, v.replace(".toLowerCase() === 'probate'", hook))


def norm_date(s):
    s = (s or "").strip()
    return L.norm_date(s) if s else ""


def norm_case(s):
    s = re.sub(r"\s+", "", (s or "").upper())
    m = re.match(r"^(?:\d{2})?(\d{2})-?([A-Z]{2})-?0*(\d{1,7})", s)
    if m:
        return "%s-%s-%06d" % (m.group(1), m.group(2), int(m.group(3)))
    return s


# ---------------------------------------------------------------- party search
PARTY_JS = '''(() => {
  const f = [...document.querySelectorAll('form')].find(x => x.action.indexOf('SearchByPartyName') >= 0);
  if (!f) return 'no-form';
  const $ = window.jQuery;
  const set = (id, v) => { const e = document.getElementById(id); if (!e) return;
    e.value = v; if ($) $(e).trigger('change').trigger('blur'); };
  set('byPartyName_FirstName', %s); set('byPartyName_MiddleName', %s); set('byPartyName_LastName', %s);
  set('byPartyName_DateFrom', %s); set('byPartyName_DateTo', %s);
  const want = %s;
  if (want !== null) {
    [...f.querySelectorAll('input[type=checkbox]')].forEach(cb => {
      const m = cb.id.match(/byPartyName_CaseTypes_(\\d+)__CaseTypeChecked/);
      if (!m) { if (cb.classList.contains('checkAll')) cb.checked = false; return; }
      const d = document.getElementById('byPartyName_CaseTypes_' + m[1] + '__Description');
      cb.checked = !!(d && want.indexOf((d.value || '').trim().toLowerCase()) >= 0);
      if ($) $(cb).trigger('change');
    });
  }
  const b = f.querySelector('button[name=searchButton]');
  if (!b) return 'no-button';
  b.click(); return 'clicked';
})()'''

CASE_JS = '''(() => {
  const f = [...document.querySelectorAll('form')].find(x => x.action.indexOf('SearchByCaseNumber') >= 0);
  if (!f) return 'no-form';
  const e = document.getElementById('byCaseNumber_CaseNumber');
  e.value = %s; if (window.jQuery) jQuery(e).trigger('change');
  f.querySelector('button[name=searchButton]').click(); return 'clicked';
})()'''

NEXT_JS = """(() => {
  const cands = [...document.querySelectorAll('a,button')].filter(e =>
    /^(next|next page|\u203a|\u00bb|>)$/i.test((e.innerText || e.value || '').trim()));
  const n = cands.find(e => !e.disabled && e.offsetParent !== null);
  if (!n) return 'no-next';
  n.click(); return 'clicked';
})()"""


_FX = None


def scrapling_grid(html):
    """Scrapling pass over the results page: rows carrying an AlertName(<id>) case link."""
    global _FX
    if _FX is None:
        _FX = Fetch(engine_id="lee_probate")
    try:
        trs = _FX.pick(html, "lee_results_rows",
                       ["table tbody tr", "table tr", "//tr[.//a[contains(@onclick,'AlertName')]]"],
                       required=False)
    except Exception:
        return []
    out = []
    for tr in trs:
        raw = str(tr.html_content) if hasattr(tr, "html_content") else str(tr)
        if "AlertName(" in raw:
            out.append(raw)
    return out


def parse_grid(html):
    """Any Matrix results grid, columns found by header text; falls back to L.parse_cases."""
    rows = []
    sc_rows = scrapling_grid(html)
    for tbl in re.findall(r"<table[^>]*>(.*?)</table>", html or "", flags=re.S | re.I):
        hdr = [re.sub(r"<[^>]+>|\s+", " ", h).strip().lower()
               for h in re.findall(r"<th[^>]*>(.*?)</th>", tbl, flags=re.S | re.I)]
        if not any("case" in h for h in hdr):
            continue
        idx = lambda *keys: next((i for i, h in enumerate(hdr) if any(k in h for k in keys)), None)
        ci, ti, si = idx("case number", "case #", "case"), idx("type"), idx("status")
        fi, di, pi = idx("file date", "filed", "date"), idx("description", "style", "title"), idx("party", "name")
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, flags=re.S | re.I):
            cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
                     for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S | re.I)]
            if len(cells) < 3:
                continue
            txt = " ".join(cells)
            cn = re.search(r"\b((?:19|20)?\d{2}-[A-Z]{2}-\d{4,7}(?:-[A-Z0-9]+)?)\b", txt)
            idm = re.search(r"AlertName\((\d+)", tr)
            if not cn or not idm:
                continue
            g = lambda i: cells[i] if i is not None and i < len(cells) else ""
            desc = g(di) or txt
            dec = re.search(r"(?i)estate\s+of\s+(.+?)(?:\s{2,}|$)", desc)
            rows.append({"case": cn.group(1).upper(), "desc": desc,
                         "decedent": dec.group(1).strip() if dec else (g(pi) or desc),
                         "type": g(ti), "status": g(si), "filed": g(fi), "cid": idm.group(1),
                         "party": g(pi)})
    if not rows:
        rows = L.parse_cases(html)
    if not rows and sc_rows:
        # Scrapling sees case links but the column parser found none: the layout moved.
        raise SiteChanged("the results grid columns", L.BASE)
    return rows


async def submit_and_collect(page, js, out, label):
    """Run a search JS on the home page, return all grid rows (pages followed) or None."""
    html = await L.get(page, L.BASE + "/", out)
    if L.blocked(html):
        return None
    await page.sleep(3)
    await L.human(page, out)
    res = str(await page.evaluate(js) or "")
    L.log(f"  {label}: {res}", out)
    html = ""
    for _ in range(10):
        await page.sleep(3)
        html = await page.get_content()
        if L.blocked(html):
            break
        if "<table" in html.lower() or "Case Header" in html or "No records" in html or "no cases" in html.lower():
            break
    if L.blocked(html):
        L.log("  search answered with a bot-check page", out)
        return None
    if "Case Header" in html:            # number search jumped straight to the case
        cn = re.search(r"((?:19|20)?\d{2}-[A-Z]{2}-\d{4,7})\s*:", html)
        cid = re.search(r"CaseIDSelected[^0-9]{0,40}(\d{5,})", html)
        return [{"case": (cn.group(1) if cn else "").upper(), "desc": "", "decedent": "",
                 "type": "", "status": "", "filed": "", "cid": cid.group(1) if cid else "",
                 "detail_html": html}]
    rows = parse_grid(html)
    seen = {r["case"] for r in rows}
    for pg in range(2, 41):
        if str(await page.evaluate(NEXT_JS)) != "clicked":
            break
        await page.sleep(5)
        nxt = await page.get_content()
        if L.blocked(nxt):
            break
        more = [r for r in parse_grid(nxt) if r["case"] not in seen]
        if not more:
            break
        seen.update(r["case"] for r in more)
        rows += more
    if not rows:
        L.log("  0 rows; page says: " + L.plain(html)[:200], out)
    return rows


async def pull_case(job, sess, creds, c, idx, total):
    """One case: open, save page, download every document, emit the lead.
    Returns number of missing documents, or None if the case page was refused."""
    out = job.run_dir
    page = sess.page
    cn = c["case"]
    if not c.get("cid") and not c.get("detail_html"):
        raise ValueError("no case id in the grid row")
    if not await L.page_alive(page):
        if not await L.recover_page(page, creds, out) and not await sess.recycle("lost the portal page"):
            raise Blocked("could not get the portal page back")
        page = sess.page
    detail = c.get("detail_html") or await watchdog(L.open_case(page, c["cid"], out), 90, "case page")
    if not cn:
        m = re.search(r"((?:19|20)?\d{2}-[A-Z]{2}-\d{4,7})\s*:", detail or "")
        cn = c["case"] = (m.group(1).upper() if m else "UNKNOWN")
    if L.blocked(detail) or cn.replace("-", "") not in (detail or "").replace("-", ""):
        job.log(f"[{idx}/{total}] {cn}: case page refused - retrying after recovery")
        if not await L.recover_page(page, creds, out):
            if not await sess.recycle("a case page would not open"):
                raise Blocked("case pages are being refused")
            page = sess.page
        detail = await watchdog(L.open_case(page, c["cid"], out), 90, "case page") if c.get("cid") else detail
        if L.blocked(detail) or cn.replace("-", "") not in (detail or "").replace("-", ""):
            job.record_error(cn, "case page", Blocked("refused twice"))
            return None
    title = re.search(r"%s\s*:\s*([^<]+)<" % re.escape(cn), detail or "")
    desc = c.get("desc") or (title.group(1).strip() if title else "")
    dec = re.search(r"(?i)estate\s+of\s+(.+)$", desc)
    subject = (dec.group(1).strip() if dec else "") or c.get("decedent") or desc or cn
    subject = re.sub(r"(?i)^in\s+re:?\s*", "", subject)
    folder = job.lead_folder(subject, cn)
    pages_dir = os.path.join(out, "_pages")
    os.makedirs(pages_dir, exist_ok=True)
    open(os.path.join(pages_dir, f"_detail_{safe(cn, 40)}.html"), "w", encoding="utf-8").write(detail)
    open(os.path.join(folder, "_case_page.html"), "w", encoding="utf-8").write(detail)
    docs = L.parse_documents(detail)
    if not docs and "Docket Events" not in (detail or ""):
        raise SiteChanged("the docket/document list", L.BASE)
    job.log(f"[{idx}/{total}] {cn} -> {os.path.basename(folder)} ({len(docs)} docs)")
    saved, missing = 0, []
    for di, d in enumerate(docs, 1):
        path = job.doc_path(folder, cn, di, d["label"])
        if os.path.exists(path) and os.path.getsize(path) > 0:
            saved += 1
            continue
        try:
            blob = await watchdog(L.fetch_doc(sess.page, d["tok"], d["n"], out, creds, sess), 180, "document")
        except Exception as e:
            job.record_error(f"{cn} doc {di}", "document", e)
            blob = None
        if blob:
            tmp = path + ".part"
            open(tmp, "wb").write(blob)
            os.replace(tmp, path)
            saved += 1
        else:
            missing.append(d["label"])
        await sess.page.sleep(L.DOC_GAP)
        if di % L.BURST == 0:
            await sess.page.sleep(L.BURST_GAP)
        job.progress(idx - 1, total, f"{cn}: doc {di}/{len(docs)}")
    complete = saved >= len(docs)
    job.checkpoint.set(cn, folder=folder, docs=len(docs), saved=saved, complete=complete)
    job.mark_pulled(cn, folder, complete)
    row = {"record_number": cn, "record_type": c.get("type", ""), "filed_date": c.get("filed", ""),
           "subject_name": subject, "status": c.get("status", ""), "folder_path": folder,
           "url": L.BASE, "extra": json.dumps({"cid": c.get("cid"), "missing_docs": missing})}
    try:
        job.emit_lead(row, detail_html=detail)
    except Exception as e:
        job.record_error(cn, "summary/master", e)
    await sess.page.sleep(1)
    return len(missing)


# ---------------------------------------------------------------- main flow
async def main(job):
    out = job.run_dir
    inp = job.inputs
    mode = job.mode
    try:
        creds = job.creds()
    except CredsMissing as e:
        job.log("LOGIN FILE PROBLEM: " + str(e))
        return job.finish(6, str(e))
    # Scrapling pre-check: is the portal reachable from here / geo-blocked?
    try:
        with Fetch(job, tries=1) as fx:
            pg = fx.get(L.BASE + "/", allow_escalate=False)
            job.log(f"portal reachable ({pg.tier}, HTTP {pg.status})")
    except GeoBlocked:
        raise
    except Exception as e:
        job.log(f"portal pre-check: {str(e)[:80]} (normal for Akamai sites - the real browser handles it)")
    args = types.SimpleNamespace(show=bool(job.d.get("show_browser")))
    profile = job.profile()
    if job.d.get("reset_session"):
        L.scrub_akamai(profile)
    sess = L.Session(args, creds, profile, out)
    job.progress(0, 0, "starting Chrome (private profile)")
    page = await sess.open()
    code = 0
    try:
        if "Log off" not in (await page.get_content()):
            ok = await L.login(page, creds, out, manual=args.show)
            if not ok:
                job.log("sign-in refused right now - cooling down and retrying with a fresh browser")
                if not await sess.recycle("sign-in refused at start"):
                    return job.finish(2, "The clerk site refused the sign-in (bot cooldown). Try again in 20-30 min.")
                page = sess.page
        job.log("signed in")
        # ---------------- search
        types_in = [t.lower() for t in (inp.get("types") or ["probate (all kinds)"])]
        all_types = any("all case types" in t for t in types_in)
        boxes = sorted({TYPE_MAP.get(t, (t, None))[0] for t in types_in if "all case types" not in t})
        sub_filters = [TYPE_MAP[t][1] for t in types_in if t in TYPE_MAP and TYPE_MAP[t][1]]
        rows = []
        if mode == "range":
            set_portal_types(boxes or ["probate"])
            dfrom, dto = norm_date(inp.get("date_from")), norm_date(inp.get("date_to"))
            job.progress(0, 0, f"searching {', '.join(boxes)} filed {dfrom}..{dto}")
            rows = await L.gather_cases(page, dfrom, dto, out)
            if rows is None and await sess.recycle("the search was refused"):
                page = sess.page
                rows = await L.gather_cases(page, dfrom, dto, out)
        elif mode == "name":
            variants = job.d.get("name_variants_struct") or []
            dfrom, dto = norm_date(inp.get("date_from")), norm_date(inp.get("date_to"))
            want = None if all_types else json.dumps(boxes or ["probate"])
            seen = set()
            for i, v in enumerate(variants, 1):
                if not v.get("first") or len(v["last"].replace("*", "")) < 2:
                    job.log(f"  skip variant {v} (portal needs first + last)")
                    continue
                job.progress(i - 1, len(variants), f"name search {i}/{len(variants)}: {v['last']}, {v['first']} {v.get('middle','')}")
                js = PARTY_JS % (json.dumps(v["first"]), json.dumps(v.get("middle", "")), json.dumps(v["last"]),
                                 json.dumps(dfrom), json.dumps(dto), want or "null")
                got = await submit_and_collect(page, js, out, f"party {v['last']}, {v['first']}")
                if got is None:
                    if not await sess.recycle("a name search was refused"):
                        code = 4
                        break
                    page = sess.page
                    got = await submit_and_collect(page, js, out, f"party {v['last']}, {v['first']} (retry)") or []
                new = [r for r in got if r["case"] not in seen]
                seen.update(r["case"] for r in new)
                job.log(f"  variant '{v['label']}': {len(got)} rows, {len(new)} new")
                rows += new
                await page.sleep(4)
        elif mode == "number":
            nums = inp.get("numbers") or []
            if isinstance(nums, str):
                nums = [x for x in re.split(r"[,\s;]+", nums) if x]
            for i, n in enumerate(nums, 1):
                q = re.sub(r"[^A-Za-z0-9\-\*]", "", n)
                job.progress(i - 1, len(nums), f"case number {q}")
                got = await submit_and_collect(page, CASE_JS % json.dumps(q), out, f"case {q}")
                if got is None:
                    if not await sess.recycle("a case-number search was refused"):
                        code = 4
                        break
                    page = sess.page
                    got = await submit_and_collect(page, CASE_JS % json.dumps(q), out, f"case {q} (retry)") or []
                want_cn = norm_case(q)
                hit = [r for r in got if norm_case(r["case"]) == want_cn] or got
                rows += hit
                await page.sleep(3)
        if rows is None:
            return job.finish(3, "The search page did not come back cleanly (bot check). Re-run later.")
        # ---------------- filters
        if mode == "range" and (inp.get("status") or "FILED only").lower().startswith("filed"):
            before = len(rows)
            rows = [r for r in rows if L.is_filed(r.get("status", ""))]
            job.log(f"kept status FILED: {len(rows)} of {before}")
        if sub_filters:
            rows = [r for r in rows if not r.get("type") or any(re.search(f, r["type"], re.I) for f in sub_filters)]
        uniq, seen = [], set()
        for r in rows:
            if r["case"] and r["case"] not in seen:
                seen.add(r["case"])
                uniq.append(r)
        rows = uniq
        if job.d.get("limit"):
            rows = rows[:int(job.d["limit"])]
        job.log(f"{len(rows)} case(s) to pull")
        json.dump(rows, open(os.path.join(out, "search_rows.json"), "w", encoding="utf-8"), indent=1)
        # ---------------- pull each case + documents (one bad case never stops the run)
        cp = job.checkpoint
        cp.meta(total=len(rows))
        failed_docs = failed_cases = 0
        newly = already = 0          # pulled in THIS run vs skipped by the seen-memory
        streak = 0
        for idx, c in enumerate(rows, 1):
            cn = c["case"]
            job.progress(idx - 1, len(rows), f"{cn} {c.get('decedent','')[:40]}")
            st = cp.get(cn)
            if st.get("complete") and os.path.isdir(st.get("folder", "")):
                job.log(f"[{idx}/{len(rows)}] {cn} already pulled")
                already += 1
                continue
            prev = job.already_pulled(cn)
            if prev:
                job.log(f"[{idx}/{len(rows)}] {cn} pulled in an earlier run - skipped ({prev})")
                cp.set(cn, folder=prev, complete=True, earlier=True)
                already += 1
                continue
            try:
                res = await pull_case(job, sess, creds, c, idx, len(rows))
            except (SiteChanged, GeoBlocked):
                raise
            except Exception as e:
                name = type(e).__name__
                job.record_error(cn, "case", e)
                failed_cases += 1
                if "ConnectionClosed" in name or "WebSocket" in name or "browser" in str(e).lower():
                    job.log("  the browser window went away - starting a fresh one")
                    if not await sess.recycle("the browser closed"):
                        code = 4
                        break
                continue
            if res is None:
                failed_cases += 1
                streak += 1
                if streak >= 3:
                    if not await sess.recycle("three case pages in a row refused"):
                        code = 4
                        break
                    streak = 0
                continue
            streak = 0
            newly += 1
            failed_docs += res
        job.progress(len(rows), len(rows), "done")
        done = sum(1 for c in rows if cp.done(c["case"]))
        if code == 0 and (failed_docs or failed_cases or done < len(rows)):
            code = 4
        if not rows:
            msg = "0 matching cases - nothing to pull (this is a real empty result, the search page loaded fine)"
        elif code == 4:
            msg = (f"{newly} pulled this run; {done} of {len(rows)} case(s) complete; {failed_docs} document(s) and "
                   f"{failed_cases} case(s) still missing - pick RESUME to finish (see errors.csv)")
        else:
            msg = f"{newly} case(s) pulled now, {done} of {len(rows)} complete with all documents"
            if already:
                msg += f" ({already} were already pulled in an earlier run, so nothing was downloaded twice)"
        return job.finish(code, msg, cases=len(rows), complete=done, newly_pulled=newly, already_pulled=already)
    finally:
        await sess.close()


if __name__ == "__main__":
    sys.exit(Job.from_argv().run(main))
