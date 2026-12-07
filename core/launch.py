"""Python side of READYLAND COMMAND CENTER (the PowerShell menu calls this).

  python -m core.launch engines                  -> JSON list for the menu
  python -m core.launch variants "SMITH, JOHN A"  -> name variations (one per line)
  python -m core.launch run --engine ID --mode M --inputs file.json [--limit N] [--show]
  python -m core.launch resume [JOB_DIR]          -> re-run a job (finished work is skipped)
  python -m core.launch recent                    -> JSON list of recent searches
  python -m core.launch calllist                  -> CALL_LIST.xlsx from the master
  python -m core.launch summaries                 -> rebuild LEAD_SUMMARY/CONTACTS for every lead
  python -m core.launch backfill-lee [--no-ocr]   -> index the old LEE PROBATE leads
  python -m core.launch stats                     -> master row count etc.
"""
import argparse, json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import paths, registry, names, master, creds as C, profiles  # noqa: E402

os.system("")  # enable ANSI colours in the Windows console
G, Y, R, CY, DIM, B, X = "\033[92m", "\033[93m", "\033[91m", "\033[96m", "\033[90m", "\033[1m", "\033[0m"
RECENT = os.path.join(paths.runs_root(), "_recent.json")


def engines_json():
    out = []
    for m in registry.load_all():
        m = dict(m)
        m["creds_status"] = C.status(m.get("creds"), m.get("creds_fields")) if m.get("creds") else "none"
        out.append(m)
    print(json.dumps(out))


def norm_date(s):
    from datetime import datetime
    s = (s or "").strip()
    if not s:
        return ""
    for f in ("%m/%d/%Y", "%m-%d-%Y", "%Y-%m-%d", "%m/%d/%y", "%m%d%Y"):
        try:
            return datetime.strptime(s, f).strftime("%m/%d/%Y")
        except ValueError:
            pass
    raise SystemExit(f"bad date {s!r}")


def run_label(mode, inputs):
    from datetime import datetime
    if inputs.get("date_from") and inputs.get("date_to") and mode == "range":
        a = datetime.strptime(inputs["date_from"], "%m/%d/%Y").strftime("%Y-%m-%d")
        b = datetime.strptime(inputs["date_to"], "%m/%d/%Y").strftime("%Y-%m-%d")
        return f"{a}_to_{b}"
    if mode == "name":
        return "NAME_" + re.sub(r"[^A-Z0-9]+", "_", (inputs.get("name") or "").upper()).strip("_")[:50]
    if mode == "number":
        nums = inputs.get("numbers") or []
        nums = nums if isinstance(nums, list) else [nums]
        lab = "_".join(re.sub(r"[^A-Z0-9\-]", "", str(n).upper()) for n in nums[:3])
        return "NUMBER_" + lab[:60] + ("_ETC" if len(nums) > 3 else "")
    return mode.upper() + "_" + time.strftime("%Y%m%d_%H%M")


class BadInput(Exception):
    pass


def validate(eng, mode, inputs):
    """Check inputs against the manifest; raise BadInput with a plain message."""
    md = next((m for m in eng.get("modes", []) if m["id"] == mode), None)
    if not md:
        raise BadInput("this engine has no search mode '%s'" % mode)
    for inp in md.get("inputs", []):
        k, t, v = inp["key"], inp.get("type"), inputs.get(inp["key"])
        empty = v in (None, "", []) or (isinstance(v, str) and not v.strip())
        if empty:
            if inp.get("optional"):
                inputs[k] = "" if t != "multi" else (inp.get("default") or [])
                continue
            if t in ("multi", "choice") and inp.get("default"):
                inputs[k] = inp["default"]
                continue
            raise BadInput("'%s' is empty" % (inp.get("label") or k))
        if t == "date":
            try:
                inputs[k] = norm_date(str(v))
            except SystemExit:
                raise BadInput("'%s' is not a date (use mm/dd/yyyy): %r" % (inp.get("label") or k, v))
        if t == "name":
            if len(re.sub(r"[^A-Za-z]", "", str(v))) < 3:
                raise BadInput("the name is too short: %r" % v)
            if not re.search(r"[A-Za-z]{2,}.*[\s,].*[A-Za-z]", str(v)):
                raise BadInput("type a LAST and a FIRST name (e.g. SMITH, JOHN): %r" % v)
        if t == "multi" and isinstance(v, str):
            inputs[k] = [x.strip() for x in v.split(",") if x.strip()]
        if t in ("multi",) and inp.get("choices"):
            bad = [x for x in inputs[k] if x not in inp["choices"]]
            if bad:
                raise BadInput("unknown choice(s) %s" % bad)
    from datetime import datetime
    if inputs.get("date_from") and inputs.get("date_to"):
        a = datetime.strptime(inputs["date_from"], "%m/%d/%Y")
        b = datetime.strptime(inputs["date_to"], "%m/%d/%Y")
        if a > b:
            inputs["date_from"], inputs["date_to"] = inputs["date_to"], inputs["date_from"]
        if b > datetime.now().replace(hour=23, minute=59) and a > datetime.now():
            raise BadInput("both dates are in the future")
    return inputs


def make_job(eng, mode, inputs, limit=0, show=False):
    inputs = validate(eng, mode, dict(inputs))
    for k in list(inputs):
        if k.startswith("date") and isinstance(inputs[k], str):
            inputs[k] = norm_date(inputs[k])
    for md in eng.get("modes", []):
        if md["id"] == mode:
            for inp in md.get("inputs", []):
                if inp.get("type") == "list" and isinstance(inputs.get(inp["key"]), str):
                    inputs[inp["key"]] = [x.strip() for x in re.split(r"[,;\n]+", inputs[inp["key"]]) if x.strip()]
    job_id = time.strftime("%Y%m%d-%H%M%S") + "-" + mode
    run_dir = os.path.join(paths.runs_root(), eng["id"], job_id)
    os.makedirs(run_dir, exist_ok=True)
    label = run_label(mode, inputs)
    county = re.sub(r"[^A-Z0-9 ]", "", (eng.get("county") or "MULTI").upper())
    lead_base = os.path.join(paths.leads_root(), county, (eng.get("source") or eng["id"]).upper(), label)
    vs = names.variants(inputs.get("name", "")) if inputs.get("name") else []
    job = {
        "job_id": job_id, "engine": eng["id"], "mode": mode, "inputs": inputs,
        "name_variants": names.as_strings(vs), "name_variants_struct": vs,
        "run_dir": run_dir, "run_label": label, "leads_root": paths.leads_root(),
        "lead_base": lead_base, "master_path": paths.master_path(),
        "creds_name": eng.get("creds"),
        "profile_dir": profiles.profile_dir(eng.get("browser_profile")) if eng.get("browser_profile") else None,
        "proxy": paths.proxy_for(eng["id"]),
        "show_browser": bool(show or paths.config().get("show_browser") or eng.get("show_browser_default")),
        "limit": int(limit or 0), "resume": True, "readyland_root": paths.ROOT,
        "manifest": {k: v for k, v in eng.items() if k != "dir"},
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    p = os.path.join(run_dir, "job.json")
    json.dump(job, open(p, "w", encoding="utf-8"), indent=1)
    return p, job


def remember(job):
    try:
        rec = json.load(open(RECENT, encoding="utf-8")) if os.path.exists(RECENT) else []
    except Exception:
        rec = []
    item = {"engine": job["engine"], "mode": job["mode"], "inputs": job["inputs"],
            "label": job["run_label"], "run_dir": job["run_dir"], "when": job["created"],
            "engine_name": job["manifest"].get("name", job["engine"])}
    rec = [r for r in rec if not (r["engine"] == item["engine"] and r["mode"] == item["mode"]
                                  and r["inputs"] == item["inputs"])]
    rec.insert(0, item)
    json.dump(rec[:25], open(RECENT, "w", encoding="utf-8"), indent=1)


def bar(done, total, width=34):
    if not total:
        return "[" + ("." * width) + "]"
    k = int(width * done / max(total, 1))
    return "[" + "#" * k + "-" * (width - k) + "] %d/%d" % (done, total)


# --- one run per engine at a time (two browsers on one profile corrupt it) -----
_MUTEX = {}


def single_instance(engine_id):
    """True if this is the only run of this engine right now.

    A Windows named mutex, so there is no stale lock file to clean up: it is
    released automatically when the process ends, however it ends.
    """
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        name = "Local\\READYLAND_ENGINE_" + re.sub(r"[^A-Za-z0-9_]", "_", engine_id or "generic")
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = k32.CreateMutexW(None, wintypes.BOOL(True), name)
        err = ctypes.get_last_error()
        if not handle:
            return True            # could not create it: never block a real run on this
        _MUTEX[name] = handle      # keep the handle alive for the life of this process
        return err != 183          # 183 = ERROR_ALREADY_EXISTS
    except Exception:
        return True


def run_job(job_path):
    # The engine runs with cwd = its own folder, so the job file must be absolute.
    job_path = os.path.abspath(job_path)
    job = json.load(open(job_path, encoding="utf-8"))
    eng = next((e for e in registry.load_all() if e["id"] == job["engine"]), None)
    if not eng:
        print(R + "engine folder missing: " + job["engine"] + X)
        return 1
    if not single_instance(job["engine"]):
        print(Y + "  ALREADY RUNNING: %s is pulling right now in another window." % job["engine"] + X)
        print("  Let that run finish (or close it), then start again. Two browsers on one private")
        print("  profile would corrupt it and lose documents - so nothing was started here.")
        return 1
    remember(job)
    if job.get("profile_dir"):
        profiles.kill_profile_browsers(job["profile_dir"])
    cmd = list(eng.get("entry") or ["python", "engine.py"])
    if cmd and cmd[0] in ("python", "python3", "py"):
        cmd[0] = sys.executable
    cmd += ["--job", job_path]
    print(DIM + "  run folder: " + job["run_dir"] + X)
    print(DIM + "  leads go to: " + job["lead_base"] + X)
    print()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    t0 = time.time()
    try:
        p = subprocess.Popen(cmd, cwd=eng["dir"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env=env, text=True, encoding="utf-8", errors="replace", bufsize=1)
        for line in p.stdout:
            line = line.rstrip("\n")
            if line.startswith("@@PROGRESS"):
                m = re.match(r"@@PROGRESS (\d+)/(\d+) ?(.*)", line)
                if m:
                    d, t, msg = int(m.group(1)), int(m.group(2)), m.group(3)
                    el = int(time.time() - t0)
                    print(f"  {G}{bar(d, t)}{X} {DIM}{el // 60:02d}:{el % 60:02d}{X} {CY}{msg[:60]}{X}", flush=True)
                continue
            col = R if re.search(r"refus|blocked|FAILED|error|denied|challenge", line, re.I) else (
                Y if re.search(r"->|docs\)|pulled|complete", line) else "")
            print("  " + col + line + (X if col else ""), flush=True)
        rc = p.wait()
    except KeyboardInterrupt:
        try:
            p.terminate()
        except Exception:
            pass
        rc = 4
    # ingest leads.jsonl (idempotent) - covers non-python engines and Excel-locked saves
    lj = os.path.join(job["run_dir"], "leads.jsonl")
    if os.path.exists(lj):
        rows = [json.loads(l) for l in open(lj, encoding="utf-8") if l.strip()]
        try:
            a, u, q = master.upsert_many(rows)
            if q:
                print(Y + f"  MASTER_LEADS.xlsx is open in Excel - {q} row(s) queued; close Excel and run again" + X)
        except Exception as e:
            print(R + "  master write failed: " + str(e)[:100] + X)
    res = {}
    rp = os.path.join(job["run_dir"], "result.json")
    if os.path.exists(rp):
        try:
            res = json.load(open(rp, encoding="utf-8"))
        except Exception:
            pass
    if rc == 0 and job.get("mode") == "range" and job["inputs"].get("date_to"):
        from core.seen import Seen
        sn = Seen(job["engine"])
        prev = sn.meta("last_success_to")
        from datetime import datetime as _dt
        newer = (not prev) or _dt.strptime(job["inputs"]["date_to"], "%m/%d/%Y") > _dt.strptime(prev, "%m/%d/%Y")
        if newer:
            sn.set_meta(last_success_to=job["inputs"]["date_to"], last_success_inputs=job["inputs"])
    json.dump({"code": rc, "result": res, "lead_base": job["lead_base"], "run_dir": job["run_dir"]},
              open(os.path.join(paths.runs_root(), "_last_result.json"), "w", encoding="utf-8"), indent=1)
    if not res and rc not in (0,):
        cp = os.path.join(job["run_dir"], "crash.txt")
        print(R + "  the engine stopped without a result file (code %s)." % rc + X)
        if os.path.exists(cp):
            print(DIM + "  details: " + cp + X)
    if res.get("errors"):
        print(Y + "  %s record(s) skipped and logged to %s" % (res["errors"], os.path.join(job["run_dir"], "errors.csv")) + X)
    if res.get("summary"):
        print()
        print("  " + B + res["summary"] + X)
    return rc


def cmd_run(a):
    eng = next((e for e in registry.load_all() if e["id"] == a.engine), None)
    if not eng:
        print(R + "  no such engine: " + a.engine + X)
        return 8
    try:
        inputs = json.load(open(a.inputs, encoding="utf-8-sig")) if a.inputs else {}
    except Exception as e:
        print(R + "  could not read the search inputs: " + str(e)[:100] + X)
        return 8
    try:
        p, job = make_job(eng, a.mode, inputs, a.limit, a.show)
    except BadInput as e:
        print(Y + "  INPUT PROBLEM: " + str(e) + X)
        print("  Nothing was searched. Go back and fix it.")
        return 8
    return run_job(p)


def cmd_resume(a):
    d = a.job_dir
    if not d:
        rec = json.load(open(RECENT, encoding="utf-8")) if os.path.exists(RECENT) else []
        if not rec:
            print("nothing to resume yet")
            return 1
        d = rec[0]["run_dir"]
    p = os.path.join(d, "job.json")
    if not os.path.exists(p):
        print("no job.json in " + d)
        return 1
    return run_job(p)


def cmd_newsince(a):
    """Range pull from the last successful run's end date up to today."""
    from datetime import datetime, timedelta
    from core.seen import Seen
    eng = next((e for e in registry.load_all() if e["id"] == a.engine), None)
    if not eng:
        print(R + "  no such engine: " + a.engine + X)
        return 8
    md = next((m for m in eng.get("modes", []) if m["id"] == "range"), None)
    if not md:
        print(Y + "  this engine has no date-range mode, so NEW SINCE LAST RUN does not apply" + X)
        return 8
    sn = Seen(eng["id"])
    last = sn.meta("last_success_to")
    inputs = dict(sn.meta("last_success_inputs") or {})
    if last:
        start = datetime.strptime(last, "%m/%d/%Y")
        print(f"  last successful pull ended {last} - pulling {start:%m/%d/%Y} to today (overlap day is de-duplicated)")
    else:
        start = datetime.now() - timedelta(days=7)
        print(f"  no earlier successful date-range pull for this engine - pulling the last 7 days")
    for inp in md.get("inputs", []):
        if inp["key"] not in inputs and inp.get("default") is not None:
            inputs[inp["key"]] = inp["default"]
    inputs["date_from"] = start.strftime("%m/%d/%Y")
    inputs["date_to"] = datetime.now().strftime("%m/%d/%Y")
    try:
        p, job = make_job(eng, "range", inputs, a.limit, False)
    except BadInput as e:
        print(Y + "  INPUT PROBLEM: " + str(e) + X)
        return 8
    return run_job(p)


def cmd_calllist(a):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    rows = master.read_all()
    def score(r):
        f = str(r.get("flags") or "")
        s = 0
        s += 3 if r.get("phones") else 0
        s += 2 if "REAL_PROPERTY" in f else 0
        s += 2 if "LAND_WORDS" in f else 0
        s += 1 if "OUT_OF_STATE" in f else 0
        s += 1 if "HOMESTEAD" in f else 0
        s += 1 if "LONG_PAYER" in f else 0
        return s
    rows = [r for r in rows if str(r.get("call_status") or "").upper() not in ("DEAD", "DNC", "CLOSED")]
    rows.sort(key=lambda r: (-score(r), str(r.get("filed_date") or "")))
    wb = Workbook()
    ws = wb.active
    ws.title = "CALL LIST"
    cols = ["priority", "county", "source", "record_number", "subject_name", "petitioner_name",
            "petitioner_address", "phones", "emails", "attorney", "attorney_phone", "heirs",
            "property", "flags", "call_status", "notes", "folder"]
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F5130")
    for r in rows:
        ws.append([score(r)] + [str(r.get(k) or "") for k in cols[1:-1]] + ["OPEN FOLDER"])
        fp = r.get("folder_path")
        if fp:
            ws.cell(row=ws.max_row, column=len(cols)).hyperlink = fp
    for i, w in enumerate([8, 8, 12, 15, 26, 26, 34, 26, 28, 20, 14, 40, 40, 30, 12, 24, 13], 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "E2"
    p = paths.calllist_path()
    try:
        wb.save(p)
    except PermissionError:
        print(R + "  CALL_LIST.xlsx is open in Excel - close it and try again" + X)
        return 1
    print(G + f"  CALL_LIST.xlsx: {len(rows)} lead(s), best first" + X)
    print(DIM + "  " + p + X)
    return 0


def cmd_summaries(a):
    from core import summary
    rows = master.read_all()
    n = 0
    for r in rows:
        fp = r.get("folder_path")
        if not fp or not os.path.isdir(fp):
            continue
        detail = None
        cp = os.path.join(fp, "_case_page.html")
        if os.path.exists(cp):
            detail = open(cp, encoding="utf-8", errors="ignore").read()
        row = {k: ("" if v is None else str(v)) for k, v in r.items()}
        new = summary.build(fp, row, detail)
        master.upsert(new)
        n += 1
        print(f"  {G}{n:4d}{X} {r.get('record_number')} {r.get('subject_name')}")
    print(G + f"  rebuilt {n} lead summaries" + X)
    return 0


def cmd_creds_status(a):
    """Which portals have a login on file: yes/no only, never values."""
    names = set()
    if os.path.isdir(C.CREDS_DIR):
        for f in os.listdir(C.CREDS_DIR):
            if f.endswith(".json") and not f.startswith("_"):
                names.add(f[:-5])
        idx = os.path.join(C.CREDS_DIR, "_paths.json")
        if os.path.exists(idx):
            try:
                names |= set(json.load(open(idx, encoding="utf-8-sig")).keys())
            except Exception:
                pass
    for n in sorted(names):
        st = C.status(n, ["password"])
        host = ""
        try:
            host = json.load(open(C.creds_file(n), encoding="utf-8-sig")).get("host", "")
        except Exception:
            pass
        print("%-28s %-4s %s" % (n, "yes" if st == "ok" else "no", host))
    return 0


def cmd_stats(a):
    rows = master.read_all()
    by = {}
    for r in rows:
        k = f"{r.get('county')} {r.get('source')}"
        by[k] = by.get(k, 0) + 1
    print(json.dumps({"rows": len(rows), "by": by, "master": paths.master_path(),
                      "with_phones": sum(1 for r in rows if r.get("phones"))}))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd")
    sp.add_parser("engines")
    v = sp.add_parser("variants"); v.add_argument("name")
    r = sp.add_parser("run"); r.add_argument("--engine", required=True); r.add_argument("--mode", required=True)
    r.add_argument("--inputs"); r.add_argument("--limit", type=int, default=0); r.add_argument("--show", action="store_true")
    rs = sp.add_parser("resume"); rs.add_argument("job_dir", nargs="?")
    ns = sp.add_parser("newsince"); ns.add_argument("--engine", required=True); ns.add_argument("--limit", type=int, default=0)
    sp.add_parser("creds-status")
    sp.add_parser("recent"); sp.add_parser("calllist"); sp.add_parser("summaries"); sp.add_parser("stats")
    b = sp.add_parser("backfill-lee"); b.add_argument("--no-ocr", action="store_true")
    a = ap.parse_args()
    if a.cmd == "engines":
        return engines_json() or 0
    if a.cmd == "variants":
        for s, vv in zip(names.as_strings(names.variants(a.name)), names.variants(a.name)):
            print(f"{s}  ({vv['label']})")
        return 0
    if a.cmd == "recent":
        print(open(RECENT, encoding="utf-8").read() if os.path.exists(RECENT) else "[]")
        return 0
    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "resume":
        return cmd_resume(a)
    if a.cmd == "newsince":
        return cmd_newsince(a)
    if a.cmd == "calllist":
        return cmd_calllist(a)
    if a.cmd == "summaries":
        return cmd_summaries(a)
    if a.cmd == "creds-status":
        return cmd_creds_status(a)
    if a.cmd == "stats":
        return cmd_stats(a)
    if a.cmd == "backfill-lee":
        from core import backfill_lee
        return backfill_lee.run(ocr=not a.no_ocr)
    ap.print_help()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except KeyboardInterrupt:
        print(Y + "  stopped - pick RESUME to continue" + X)
        sys.exit(4)
    except Exception as e:
        import traceback
        p = os.path.join(paths.runs_root(), "launcher_crash.txt")
        open(p, "a", encoding="utf-8").write(traceback.format_exc())
        print(R + "  The launcher hit a problem: %s: %s" % (type(e).__name__, str(e)[:150]) + X)
        print("  Details saved to " + p)
        sys.exit(1)
