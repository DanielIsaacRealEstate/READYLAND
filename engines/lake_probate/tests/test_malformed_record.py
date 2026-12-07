"""T16 - one malformed record must never end the run.

Runs the real engine against the live portal for 2 cases, but breaks the second
case's docket call (as a malformed/500 record would). Expects:
  * the first case still lands with its documents,
  * the broken case is written to errors.csv,
  * the run finishes with exit code 4 (partial) instead of crashing.

    python tests\test_malformed_record.py
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(ENGINE))
sys.path.insert(0, ENGINE)
sys.path.insert(0, ROOT)

import lake_api
import engine
from core.job import Job

SRC_JOB = os.path.join(ROOT, "runs", "lake_probate")


def newest_job_template():
    for d in sorted(os.listdir(SRC_JOB), reverse=True):
        p = os.path.join(SRC_JOB, d, "job.json")
        if os.path.exists(p):
            return p
    raise SystemExit("no earlier lake_probate run to copy a job.json from - run the engine once first")


def main():
    tmp = tempfile.mkdtemp(prefix="lake_t16_")
    d = json.load(open(newest_job_template(), encoding="utf-8-sig"))
    d["run_dir"] = os.path.join(tmp, "run")
    d["lead_base"] = os.path.join(tmp, "leads")
    d["limit"] = 2
    d["mode"] = "range"
    d["inputs"] = {"types": ["Probate/Guardianship"], "date_from": "12/03/2026",
                   "date_to": "12/04/2026", "status": "All statuses"}
    job_path = os.path.join(tmp, "job.json")
    json.dump(d, open(job_path, "w", encoding="utf-8"), indent=1)

    real = lake_api.LakeAPI.dockets
    calls = {"n": 0}

    def flaky(self, sid):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("simulated malformed record: HTTP 500 on the docket list")
        return real(self, sid)

    lake_api.LakeAPI.dockets = flaky
    try:
        rc = Job(job_path).run(engine.main)
    finally:
        lake_api.LakeAPI.dockets = real

    err = os.path.join(tmp, "run", "errors.csv")
    rows = open(err, encoding="utf-8-sig").read().splitlines() if os.path.exists(err) else []
    res = json.load(open(os.path.join(tmp, "run", "result.json"), encoding="utf-8"))
    pdfs = sum(1 for r, _, fs in os.walk(os.path.join(tmp, "leads")) for f in fs if f.endswith(".pdf"))
    print("exit code      :", rc)
    print("errors.csv rows:", max(0, len(rows) - 1), rows[1:2])
    print("pdfs on disk   :", pdfs)
    print("summary        :", res.get("summary"))
    ok = rc == 4 and len(rows) > 1 and pdfs > 0
    print("RESULT:", "PASS" if ok else "FAIL")
    if ok:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print("kept", tmp, "for inspection")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
