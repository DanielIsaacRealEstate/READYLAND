import csv, os, time
import land_q_harvest as Q

MISSING = [("Sussex", "DE"), ("Washington", "AR"), ("York", "ME"), ("Waukesha", "WI"),
           ("Mecklenburg", "NC"), ("Deschutes", "OR"), ("Pickens", "SC"), ("Sevier", "TN"),
           ("San Luis Obispo", "CA"), ("Oklahoma", "OK"), ("Shelby", "TN"), ("Clallam", "WA"),
           ("Clark", "WA"), ("Cowlitz", "WA")]

RAW = os.path.expanduser("~/zillow_recon/out/MOTIVATED_LAND_Q_raw.csv")

# existing ids (avoid dupes)
existing = set()
for r in csv.DictReader(open(RAW, encoding="utf-8")):
    existing.add(r["PID"])
print("existing rows:", len(existing))

# fresh auth, then verify unblocked with a probe on Shelby
Q.S, Q.H = Q.auth()
probe = Q.search("Shelby", "TN", {"out_of_state_owner": True}, 0, size=1)
rc = probe.get("result_count")
print("Shelby probe result_count:", rc)
if not rc:
    print("STILL BLOCKED — waiting 90s and re-authing once")
    time.sleep(90); Q.S, Q.H = Q.auth()

props = Q.harvest(MISSING)
cols = ["county", "state", "address", "city", "zip", "owner", "owner_type", "owner_mailing",
        "est_value", "est_equity", "equity_pct", "yrs_owned", "lot_acres", "last_sold",
        "auction_date", "motiv_s", "lat", "lng", "id"]
new = 0
with open(RAW, "a", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    for r in props.values():
        if str(r["id"]) in existing:
            continue
        r["motiv_s"] = "|".join(sorted(m for m in r["motiv"] if m))
        w.writerow([r.get(c) for c in cols]); new += 1
print("APPENDED new rows:", new)
