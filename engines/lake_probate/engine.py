"""READYLAND engine: Lake County Clerk court records - Probate/Guardianship.

Portal: https://courtrecords.lakecountyclerk.org/showcaseweb/  (ShowCaseWeb v4.2.21)

Talks to the portal's own JSON API (learned from live traffic; see lake_api.py),
so it needs no browser and no Cloudflare work - it signs in with Daniel's login,
searches, reads the case, and downloads the actual documents into per-lead folders.

Modes (see manifest.json): range | name | number.

Read-only. "View on request" filings are flagged, never requested.
"""
import json
import os
import re
import sys
import time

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
    print("lake_probate engine: python engine.py --job <job.json>")
    sys.exit(0)

from lake_api import (LakeAPI, AuthFailed, COURT_TYPES, is_viewable, needs_request,
                      norm_date, portal_date, clean, SEARCH_CAP)
from core.job import Job, safe
from core.creds import CredsMissing
from core.fetch import Fetch
from datetime import date, datetime, timedelta

BASE = "https://courtrecords.lakecountyclerk.org/"

TYPE_MAP = {                     # menu choice -> court type id
    "probate (all kinds)": COURT_TYPES["probate"],
    "probate/guardianship": COURT_TYPES["probate"],
    "guardianship": COURT_TYPES["guardianship"],
    "circuit civil": COURT_TYPES["circuit civil"],
    "county civil": COURT_TYPES["county civil"],
}
TYPE_NAME = {v: k.title() for k, v in COURT_TYPES.items()}


def d(s):
    """mm/dd/yyyy -> date"""
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", norm_date(s))
    return date(int(m.group(3)), int(m.group(1)), int(m.group(2))) if m else None


def fmt(dt):
    return dt.strftime("%m/%d/%Y")


# ------------------------------------------------------------------- searching
def search_window(api, job, tid, dfrom, dto, depth=0, status_id=None):
    """One search; splits the window in half while the portal caps the answer.

    The portal ignores a comma list of courtTypeID (it silently drops the filter and
    answers with every court type), so each type is searched on its own.
    """
    rows, truncated = api.search(courtTypeID=tid, caseStatusID=status_id,
                                 FromFileDate=fmt(dfrom), ToFileDate=fmt(dto))
    if not truncated:
        return rows, depth, True
    span = (dto - dfrom).days + 1
    if span <= 1:
        job.log("  WARNING: %s alone returns the portal's %d-row cap - keeping what came back"
                % (fmt(dfrom), SEARCH_CAP))
        return rows, depth, False
    mid = dfrom + timedelta(days=span // 2 - 1)
    job.log("  %s..%s hit the %d-row cap - splitting" % (fmt(dfrom), fmt(dto), SEARCH_CAP))
    a, d1, ca = search_window(api, job, tid, dfrom, mid, depth + 1, status_id)
    time.sleep(0.3)
    b, d2, cb = search_window(api, job, tid, mid + timedelta(days=1), dto, depth + 1, status_id)
    seen = {r["caseNumber"] for r in a}
    return a + [r for r in b if r["caseNumber"] not in seen], max(d1, d2), (ca and cb)


def norm_case(s):
    """Accept 35-2026-CP-002746-AXXX-01, 35CP2746, 2026CP2746 ... -> portal form if possible."""
    s = re.sub(r"\s+", "", (s or "").upper())
    m = re.match(r"^(?:\d{2})?(\d{4})-?([A-Z]{2})-?0*(\d{1,6})(?:-[A-Z]+-?\d*)?$", s)
    if m:
        return "35-%s-%s-%06d-AXXX-01" % (m.group(1), m.group(2), int(m.group(3)))
    return s


# ---------------------------------------------------------------------- one case
def party_table_html(parties, atts):
    """The parties table core.summary reads (so CONTACTS.csv is filled properly)."""
    L = ['<table summary="case parties"><thead><tr><th>Party Name</th><th>Connection</th>'
         '<th>Attorney</th><th>Atty Phone</th><th>DOB</th></tr></thead><tbody>']
    for p in parties:
        a = atts.get(p.get("partyID"), [])
        names = ", ".join(clean(x.get("fullName") or x.get("attorneyName") or "") for x in a)
        phones = ", ".join(clean(x.get("phoneNumber") or x.get("phone") or "") for x in a)
        L.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                 % (clean(p.get("fullName")), clean(p.get("partyType")), names, phones,
                    portal_date(p.get("dob"))))
    L.append("</tbody></table>")
    return "\n".join(L)


def subject_of(case, parties):
    """Decedent / ward name, else the case's own party name."""
    for p in parties:
        if re.search(r"deceased|decedent|ward", clean(p.get("partyType")), re.I):
            return clean(p.get("fullName"))
    return clean(case.get("name")) or clean(case.get("lastName")) or case.get("caseNumber")


def pull_case(job, api, c, idx, total):
    """Read one case and download every document that is openly viewable.
    Returns (missing_docs, view_on_request_count)."""
    cn = c["caseNumber"]
    sid = c.get("sid")
    if not sid:
        raise ValueError("no case key in the search row")
    parties = api.parties(sid)
    atts = {}
    for p in parties:
        if p.get("partyAttorneyCount"):
            atts[p.get("partyID")] = api.attorneys(sid, p.get("partyID"))
            time.sleep(0.2)
    dockets = api.dockets(sid)
    subject = subject_of(c, parties)
    folder = job.lead_folder(subject, cn)

    html = party_table_html(parties, atts)
    open(os.path.join(folder, "_case_page.html"), "w", encoding="utf-8").write(html)
    with open(os.path.join(folder, "_case.json"), "w", encoding="utf-8") as f:
        json.dump({"case": c, "parties": parties, "attorneys": atts, "dockets": dockets}, f, indent=1)

    viewable = [x for x in sorted(dockets, key=lambda x: x.get("seqPos") or 0) if is_viewable(x)]
    vor = [x for x in dockets if needs_request(x)]
    job.log("[%d/%d] %s -> %s (%d open doc(s)%s)"
            % (idx, total, cn, os.path.basename(folder), len(viewable),
               ", %d need a records request" % len(vor) if vor else ""))

    saved, missing = 0, []
    for di, doc in enumerate(viewable, 1):
        path = job.doc_path(folder, cn, di, doc.get("description") or "DOCUMENT")
        if os.path.exists(path) and os.path.getsize(path) > 0:
            saved += 1
            continue
        try:
            blob = api.document(sid, [doc["docketID"]])
        except Exception as e:
            job.record_error("%s doc %d %s" % (cn, di, doc.get("description", "")), "document", e)
            blob = None
        if blob and blob[:4] == b"%PDF":
            tmp = path + ".part"
            with open(tmp, "wb") as f:
                f.write(blob)
            os.replace(tmp, path)
            saved += 1
        else:
            missing.append(doc.get("description") or ("docket %s" % doc.get("docketNumber")))
        time.sleep(0.4)
        job.progress(idx - 1, total, "%s: doc %d/%d" % (cn, di, len(viewable)))

    complete = saved >= len(viewable)
    job.checkpoint.set(cn, folder=folder, docs=len(viewable), saved=saved, complete=complete)
    job.mark_pulled(cn, folder, complete)

    dec = next((p for p in parties if re.search(r"deceased|decedent|ward", clean(p.get("partyType")), re.I)), None)
    pet = next((p for p in parties if re.search(r"petitioner|personal rep", clean(p.get("partyType")), re.I)), None)
    atty_names = ", ".join(clean(a.get("fullName") or a.get("attorneyName"))
                          for v in atts.values() for a in v if (a.get("fullName") or a.get("attorneyName")))
    atty_phone = ", ".join(clean(a.get("phoneNumber") or a.get("phone"))
                           for v in atts.values() for a in v if (a.get("phoneNumber") or a.get("phone")))
    flags = []
    if vor:
        flags.append("VIEW_ON_REQUEST")
    if not viewable:
        flags.append("NO_DOCUMENTS_VIEWABLE")
    row = {
        "record_number": cn,
        "record_type": clean(c.get("caseType")),
        "filed_date": portal_date(c.get("fileDate")),
        "subject_name": subject,
        "date_of_death": portal_date(dec.get("dod")) if dec else "",
        "petitioner_name": clean(pet.get("fullName")) if pet else "",
        "attorney": atty_names,
        "attorney_phone": atty_phone,
        "status": clean(c.get("caseStatus")),
        "folder_path": folder,
        "url": BASE,
        "flags": "; ".join(flags),
        "extra": json.dumps({"sid": sid, "dockets": len(dockets), "viewable": len(viewable),
                             "view_on_request": [clean(x.get("description")) for x in vor],
                             "missing_docs": missing}),
    }
    try:
        job.emit_lead(row, detail_html=html)
    except Exception as e:
        job.record_error(cn, "summary/master", e)
    return len(missing), len(vor), saved, len(viewable)


# ------------------------------------------------------------------------ main
def main(job):
    inp = job.inputs
    mode = job.mode
    try:
        creds = job.creds()
    except CredsMissing as e:
        job.log("LOGIN FILE PROBLEM: " + str(e))
        return job.finish(6, str(e))

    # VPN gate: the county's records hosts only answer from a US address.
    fx = job.fetcher()
    reachable = False
    fx.tries = 1          # one quick probe; a slow retry loop here would just delay the VPN message
    try:
        pg = fx.get(BASE, allow_escalate=False)
        reachable = getattr(pg, "status", 0) == 200
    except Exception as e:
        job.log("Lake portal check failed: %s" % str(e)[:120])
    fx.tries = 4
    if not reachable:
        return job.finish(4, "Lake unreachable - turn on your US VPN.")

    api = LakeAPI(fx, creds, log=job.log)
    try:
        api.login()
        job.log("signed in")
    except AuthFailed as e:
        return job.finish(2, "%s. Try again later; nothing was changed on the account." % e)

    ids = [TYPE_MAP.get(t.lower(), COURT_TYPES["probate"]) for t in (inp.get("types") or ["Probate/Guardianship"])]
    ids = sorted(set(ids)) or [COURT_TYPES["probate"]]
    rows = []
    code = 0
    try:
        if mode == "range":
            a, b = d(inp.get("date_from")), d(inp.get("date_to"))
            if not a or not b:
                return job.finish(8, "Both dates are needed (mm/dd/yyyy). Nothing was pulled.")
            if a > b:
                a, b = b, a
            open_only = (inp.get("status") or "").lower().startswith("open")
            status_id = 1 if open_only else None      # 1 = OPEN, from sci/casestatuses/list
            job.progress(0, 0, "searching %s..%s" % (fmt(a), fmt(b)))
            for n, tid in enumerate(ids, 1):        # one search per court type
                job.log("  court type %s%s" % (TYPE_NAME.get(tid, tid), " (OPEN only)" if open_only else ""))
                part, depth, _ = search_window(api, job, tid, a, b, status_id=status_id)
                if depth:
                    job.log("    the date range was split %d time(s) to stay under the portal cap" % depth)
                seen_t = {r["caseNumber"] for r in rows}
                rows += [r for r in part if r["caseNumber"] not in seen_t]
                if n < len(ids):
                    time.sleep(0.4)
        elif mode == "name":
            variants = job.d.get("name_variants_struct") or []
            seen = set()
            for i, v in enumerate(variants, 1):
                last = (v.get("last") or "").replace("*", "")
                first = (v.get("first") or "").replace("*", "")
                if len(last) < 2:
                    continue
                job.progress(i - 1, len(variants), "name search %d/%d: %s"
                             % (i, len(variants), v.get("label") or last))
                for mt, mname in ((0, "exact"), (2, "starts with")):
                    try:
                        got, _ = api.search(LastName=last, FirstName=first or None,
                                            MatchType=mt, courtTypeID=ids[0],
                                            FromFileDate=norm_date(inp.get("date_from")),
                                            ToFileDate=norm_date(inp.get("date_to")))
                    except Exception as e:
                        job.log("  variant '%s' (%s) failed: %s" % (v.get("label"), mname, str(e)[:80]))
                        continue
                    new = [r for r in got if r["caseNumber"] not in seen]
                    seen.update(r["caseNumber"] for r in new)
                    rows += new
                    job.log("  variant '%s' %s: %d row(s), %d new" % (v.get("label"), mname, len(got), len(new)))
                    if new or got:
                        break
                    time.sleep(0.3)
        elif mode == "number":
            nums = inp.get("numbers") or []
            if isinstance(nums, str):
                nums = [x for x in re.split(r"[,\s;]+", nums) if x]
            for i, n in enumerate(nums, 1):
                want = norm_case(n)
                job.progress(i - 1, len(nums), "case number %s" % want)
                got, _ = api.search(CaseNumber=want)
                if not got:
                    got, _ = api.search(CaseNumber=re.sub(r"[^A-Za-z0-9]", "", n))
                seen = set()
                rows += [r for r in got if not (r["caseNumber"] in seen or seen.add(r["caseNumber"]))]
                job.log("  %s -> %d case(s)" % (want, len(got)))
                time.sleep(0.3)
            rows = [r for r in rows if r["caseNumber"] in {norm_case(n) for n in nums}] or rows
        else:
            return job.finish(8, "Unknown mode '%s'." % mode)

        # de-dupe, filter, limit
        uniq, seen = [], set()
        for r in rows:
            if r["caseNumber"] and r["caseNumber"] not in seen:
                seen.add(r["caseNumber"])
                uniq.append(r)
        rows = uniq
        if mode == "range" and (inp.get("status") or "").lower().startswith("open"):
            before = len(rows)
            rows = [r for r in rows if clean(r.get("caseStatus")).upper() != "CLOSED"]
            job.log("kept OPEN cases: %d of %d" % (len(rows), before))
        if mode == "range" and not (inp.get("wod") or "").lower().startswith("include"):
            before = len(rows)
            rows = [r for r in rows if "WILL ON DEPOSIT" not in clean(r.get("caseType")).upper()]
            if before - len(rows):
                job.log("skipped %d WILL ON DEPOSIT case(s) - no estate, not a lead" % (before - len(rows)))
        if job.d.get("limit"):
            rows = rows[:int(job.d["limit"])]
        job.log("%d case(s) to pull" % len(rows))
        json.dump(rows, open(os.path.join(job.run_dir, "search_rows.json"), "w", encoding="utf-8"), indent=1)

        cp = job.checkpoint
        cp.meta(total=len(rows))
        newly = already = failed_cases = failed_docs = vor_total = docs_here = 0
        for idx, c in enumerate(rows, 1):
            cn = c["caseNumber"]
            job.progress(idx - 1, len(rows), "%s %s" % (cn, clean(c.get("name"))[:40]))
            st = cp.get(cn)
            if st.get("complete") and os.path.isdir(st.get("folder", "")):
                job.log("[%d/%d] %s already pulled" % (idx, len(rows), cn))
                already += 1
                continue
            prev = job.already_pulled(cn)
            if prev:
                job.log("[%d/%d] %s pulled in an earlier run - skipped (%s)" % (idx, len(rows), cn, prev))
                cp.set(cn, folder=prev, complete=True, earlier=True)
                already += 1
                continue
            try:
                miss, vor, got, wanted = pull_case(job, api, c, idx, len(rows))
            except AuthFailed:
                raise
            except Exception as e:
                job.record_error(cn, "case", e)
                failed_cases += 1
                continue
            failed_docs += miss
            vor_total += vor
            docs_here += got
            newly += 1
        job.progress(len(rows), len(rows), "done")

        done = sum(1 for c in rows if cp.done(c["caseNumber"]))
        if failed_docs or failed_cases or done < len(rows):
            code = 4
        if not rows:
            msg = "0 matching cases - nothing to pull (this is a real empty result, the search worked)"
        elif code == 4:
            msg = ("%d pulled this run; %d of %d case(s) complete; %d document(s) and %d case(s) still missing "
                   "- pick RESUME to finish (see errors.csv)" % (newly, done, len(rows), failed_docs, failed_cases))
        elif newly == 0 and already:
            msg = ("nothing new - %d case(s) were already pulled in an earlier run, so nothing was downloaded twice"
                   % already)
        else:
            if docs_here:
                msg = "%d case(s) pulled now, %d of %d complete; %d document(s) downloaded" % (
                    newly, done, len(rows), docs_here)
            else:
                msg = ("%d case(s) pulled now, %d of %d complete - but no documents were downloadable "
                       "for these cases" % (newly, done, len(rows)))
            if already:
                msg += " (%d were already pulled in an earlier run, so nothing was downloaded twice)" % already
            if vor_total:
                msg += "; %d filing(s) are 'view on request' - flagged in the sheet, never requested" % vor_total
        return job.finish(code, msg, cases=len(rows), complete=done, newly_pulled=newly,
                          already_pulled=already, view_on_request=vor_total, documents=docs_here)
    finally:
        try:
            fx.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(Job.from_argv().run(main))
