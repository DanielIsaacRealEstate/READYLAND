"""Edge-case test runner for buyers_permits_<county> engines.
Usage:  python tests/run_tests.py <work_dir> [quick]
Creates job.json files under <work_dir>, runs engine.py like the launcher does, checks exit codes / outputs.
Network-hitting tests use small windows. Never needs credentials."""
import json, os, subprocess, sys, time, shutil, glob
ENG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ENG, "_testwork"))
M = json.load(open(os.path.join(ENG, "manifest.json"), encoding="utf-8"))
C = M["county"]; os.makedirs(WORK, exist_ok=True)
RES = []

def job(name, inputs, **kw):
    rd = os.path.join(WORK, "runs", name); os.makedirs(rd, exist_ok=True)
    label = kw.pop("label", name)
    j = {"job_id": name, "engine": M["id"], "mode": "range", "inputs": inputs, "run_dir": rd,
         "leads_root": os.path.join(WORK, "LEADS"), "run_label": label,
         "lead_base": os.path.join(WORK, "LEADS", C.upper(), "BUYERS", label), "master_path": "",
         "creds_name": None, "proxy": None, "show_browser": False, "limit": 0, "resume": True,
         "readyland_root": os.path.abspath(os.path.join(ENG, "..", "..")), "manifest": M}
    j.update(kw); p = os.path.join(rd, "job.json"); json.dump(j, open(p, "w"), indent=1); return p, j

def run(p, env=None, timeout=3600):
    t = time.time()
    r = subprocess.run([sys.executable, "engine.py", "--job", p], cwd=ENG, capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, **(env or {})), encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr, round(time.time() - t)

def result(j):
    try: return json.load(open(os.path.join(j["run_dir"], "result.json"), encoding="utf-8"))
    except Exception: return {}

def check(name, cond, detail):
    RES.append((name, "PASS" if cond else "FAIL", detail)); print(("PASS " if cond else "FAIL ") + name + " :: " + detail[:300], flush=True)

def no_traceback(out): return "Traceback" not in out

quick = "quick" in sys.argv
# 1 bad date
p, j = job("bad_date", {"date_from": "13/45/2026", "date_to": "11/30/2026"}); c, o, s = run(p)
check("bad input: impossible date", c == 1 and "BAD INPUT" in o and no_traceback(o), f"exit {c}, {s}s, {result(j).get('summary','')}")
# 2 reversed range
p, j = job("bad_range", {"date_from": "11/30/2026", "date_to": "11/01/2026"}); c, o, s = run(p)
check("bad input: from after to", c == 1 and "after" in o and no_traceback(o), f"exit {c}, {s}s")
# 3 junk numbers
p, j = job("bad_int", {"date_from": "11/01/2026", "date_to": "11/02/2026", "deed_days": "abc"}); c, o, s = run(p)
check("bad input: deed_days=abc", c == 1 and no_traceback(o), f"exit {c}, {s}s")
# 4 missing package (shim makes openpyxl unimportable)
shim = os.path.join(WORK, "shim"); os.makedirs(shim, exist_ok=True); open(os.path.join(shim, "openpyxl.py"), "w").write("raise ImportError('simulated missing openpyxl')\n")
p, j = job("missing_pkg", {"date_from": "11/01/2026", "date_to": "11/02/2026"}); c, o, s = run(p, env={"PYTHONPATH": shim})
check("missing package (openpyxl)", c == 1 and "MISSING PYTHON PACKAGES" in o and "pip install" in o and no_traceback(o), f"exit {c}, {s}s; result={result(j).get('summary','')}")
# 5 zero results (window long ago, deeds last 1 day, no details)
p, j = job("zero", {"date_from": "01/01/1995", "date_to": "01/07/1995", "deed_days": 1, "details": False, "sunbiz": False}); c, o, s = run(p)
check("zero results", c in (0,) and no_traceback(o), f"exit {c}, {s}s, {result(j).get('summary','')[:200]}")
# 6 portal unreachable (dead proxy = network down / blocked)
p, j = job("netdown", {"date_from": "11/01/2026", "date_to": "11/03/2026", "deed_days": 3, "details": False, "sunbiz": False}, proxy="http://127.0.0.1:9")
c, o, s = run(p)
check("network down / blocked portal", c in (2, 4) and s < 240 and no_traceback(o) and os.path.exists(os.path.join(j["run_dir"], "result.json")), f"exit {c}, {s}s, {result(j).get('summary','')[:220]}")
if not quick:
    # 7 real run small window
    inp = {"date_from": "11/16/2026", "date_to": "11/30/2026", "deed_days": 30, "details": os.environ.get("RL_TEST_DETAILS", "1") == "1", "sunbiz": True, "top_buyers": 5}
    p, j = job("real", inp, label="2026-11-16_to_2026-11-30"); c, o, s = run(p)
    wb = glob.glob(os.path.join(j["lead_base"], "BUYERS_*.xlsx"))
    check("real run", c in (0, 4) and wb and no_traceback(o), f"exit {c}, {s}s, {result(j).get('summary','')[:250]}")
    files1 = sorted(glob.glob(os.path.join(j["lead_base"], "**", "*"), recursive=True))
    # 8 re-run: no duplicates
    c2, o2, s2 = run(p); files2 = sorted(glob.glob(os.path.join(j["lead_base"], "**", "*"), recursive=True))
    import pandas as pd
    mp = os.path.join(WORK, "LEADS", "BUYERS_MASTER.xlsx"); mm = pd.read_excel(mp, sheet_name="MASTER_BUYERS", dtype=str)
    check("re-run: no duplicate files / master rows", c2 in (0, 4) and files1 == files2 and mm.id.duplicated().sum() == 0, f"exit {c2}, {s2}s, files {len(files1)}->{len(files2)}, master rows {len(mm)} dup {mm.id.duplicated().sum()}")
    # 9 user edits in master survive
    mm.loc[mm.index[0], "call_status"] = "TEST CALLED"; mm.loc[mm.index[0], "notes"] = "keep me"
    with pd.ExcelWriter(mp) as w: mm.to_excel(w, sheet_name="MASTER_BUYERS", index=False)
    run(p); m3 = pd.read_excel(mp, sheet_name="MASTER_BUYERS", dtype=str)
    check("master: user call_status/notes preserved", (m3.call_status == "TEST CALLED").sum() == 1 and (m3.notes == "keep me").sum() == 1, f"rows {len(m3)}")
    # 10 interrupted run / corrupted cache -> resume
    cache = os.path.join(j["run_dir"], "cache"); hit = sorted(glob.glob(os.path.join(cache, "d_*.json")))
    for f in hit[:3]: os.remove(f)
    for f in hit[3:5]: open(f, "w").write('{"broken": ')
    for f in glob.glob(os.path.join(cache, "lake_*.csv"))[:1] + glob.glob(os.path.join(cache, "leeco_*.csv"))[:1]: os.remove(f)
    jj = json.load(open(p)); jj["proxy"] = "http://127.0.0.1:9"; json.dump(jj, open(p, "w"))
    c4, o4, s4 = run(p)
    check("network drop mid-run -> partial, not crash", c4 in (2, 3, 4) and no_traceback(o4), f"exit {c4}, {s4}s, {result(j).get('summary','')[:200]}")
    jj["proxy"] = None; json.dump(jj, open(p, "w")); c5, o5, s5 = run(p)
    check("resume after drop/corrupt cache -> complete", c5 in (0, 4) and "NETWORK" not in result(j).get("summary","") and no_traceback(o5), f"exit {c5}, {s5}s, {result(j).get('summary','')[:200]}")
    # 11 workbook open in Excel (simulated lock on Windows only)
    if os.name == "nt":
        wbp = wb[0]
        lock = subprocess.Popen(["powershell", "-NoProfile", "-Command", f"$f=[System.IO.File]::Open('{wbp}','Open','ReadWrite','None'); Start-Sleep 600"])
        time.sleep(4); c6, o6, s6 = run(p); lock.kill(); time.sleep(1)
        alt = glob.glob(os.path.join(j["lead_base"], "BUYERS_*_NEW_*.xlsx"))
        check("workbook open in Excel -> saved as _NEW, no crash", c6 in (0, 4) and alt and no_traceback(o6), f"exit {c6}, {s6}s, alt={[os.path.basename(a) for a in alt]}")
        for a in alt: os.remove(a)
        mlock = subprocess.Popen(["powershell", "-NoProfile", "-Command", f"$f=[System.IO.File]::Open('{mp}','Open','ReadWrite','None'); Start-Sleep 600"])
        time.sleep(4); c7, o7, s7 = run(p); mlock.kill()
        check("BUYERS_MASTER open in Excel -> warns, no crash", c7 in (0, 4) and no_traceback(o7) and "open in Excel" in o7, f"exit {c7}, {s7}s")
fails = [r for r in RES if r[1] == "FAIL"]
with open(os.path.join(WORK, "test_results.json"), "w") as f: json.dump(RES, f, indent=1)
print("\n%d/%d passed" % (len(RES) - len(fails), len(RES))); sys.exit(1 if fails else 0)
