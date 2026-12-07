"""T7 - the portal token dies mid-run; the engine must sign in again and carry on.

The bearer token lives about an hour. A long pull outlives it, so every read has
to survive a 401. This breaks the token on purpose and checks the next calls work.

    python tests\test_session_recovery.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(ENGINE))
sys.path.insert(0, ENGINE)
sys.path.insert(0, ROOT)

from core.fetch import Fetch
from lake_api import LakeAPI

CREDS = os.path.join(ROOT, "creds", "lake_court.json")


def main():
    creds = json.load(open(CREDS, encoding="utf-8-sig"))
    fx = Fetch(engine_id="lake_probate", min_gap=0.3)
    api = LakeAPI(fx, creds, log=lambda m: print("   " + m))
    api.login()
    rows, _ = api.search(courtTypeID=23, FromFileDate="12/01/2026", ToFileDate="12/02/2026")
    good = rows[0]["caseNumber"]
    print("before:", good, "| parties:", len(api.parties(rows[0]["sid"])))

    api.token = "expired.token.value"      # simulate the hour running out
    api.expires = 0
    print("token broken on purpose")
    try:
        rows2, _ = api.search(courtTypeID=23, FromFileDate="12/01/2026", ToFileDate="12/02/2026")
        ok_search = [r["caseNumber"] for r in rows2] == [r["caseNumber"] for r in rows]
    except Exception as e:
        print("FAIL: search did not recover:", e)
        ok_search = False
    print("after :", "search recovered" if ok_search else "search FAILED")

    api.token = "expired.token.value"      # break it again for the case read
    api.expires = 0
    try:
        n = len(api.parties(rows[0]["sid"]))
        ok_case = n > 0
        print("case read recovered, parties:", n)
    except Exception as e:
        ok_case = False
        print("FAIL: case read did not recover:", e)
    fx.close()
    print("RESULT:", "PASS" if (ok_search and ok_case) else "FAIL")
    return 0 if (ok_search and ok_case) else 1


if __name__ == "__main__":
    sys.exit(main())
