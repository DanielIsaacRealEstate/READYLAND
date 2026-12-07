"""READYLAND buyer puller: builders & land buyers from county PERMIT portals + recent vacant-lot DEEDS.
Same file in every engines/buyers_permits_<county>/ folder; county comes from manifest.json.
Read-only. No logins used. Exit codes per ENGINE_CONTRACT.md."""
import json, os, re, sys, time, traceback, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get("READYLAND_ROOT") or os.path.abspath(os.path.join(HERE, "..", "..")))
_missing = []
for _m in ("pandas", "openpyxl", "scrapling", "curl_cffi"):
    try: __import__(_m)
    except Exception: _missing.append(_m)
if _missing and __name__ == "__main__" and ("pandas" in _missing or "openpyxl" in _missing):
    print("MISSING PYTHON PACKAGES: %s\nFix: open the Command Center > Health/Install, or run:  python -m pip install %s" % (", ".join(_missing), " ".join(_missing)))
    try:
        jp = sys.argv[sys.argv.index("--job") + 1]; rd = json.load(open(jp, encoding="utf-8"))["run_dir"]
        json.dump({"code": 1, "leads": 0, "summary": "missing packages: " + ", ".join(_missing)}, open(os.path.join(rd, "result.json"), "w"))
    except Exception: pass
    sys.exit(1)
import pandas as pd
import buyers_lib as B

CFG = {
 "Lee": {"dor_no": 46,
   "permit_sources": {
     "Lee County unincorporated (Accela LEECO)": "leeco",
     "City of Cape Coral (EnerGov open-data feed)": "capecoral"},
   "gis": "https://gismapserver.leegov.com/gisserver910/rest/services/Layers/ParcelAddress/MapServer/0",
   "not_covered": "City of Fort Myers, Bonita Springs, Estero, Fort Myers Beach, Sanibel permit portals not pulled (separate systems)."},
 "Lake": {"dor_no": 45,
   "permit_sources": {"Lake County unincorporated (Building Services permit reports)": "lakeco"},
   "not_covered": "Cities issue their own permits (Clermont, Groveland, Minneola, Leesburg, Mount Dora, Eustis, Tavares, Fruitland Park, Lady Lake, Mascotte, Montverde, Umatilla, Howey) - not pulled. Deeds come from FL DOR sale file (official, lags 1-3 months)."},
}
CC_URL = "https://services1.arcgis.com/MZl3VrkZJOk1VhY4/arcgis/rest/services/Building_Permits/FeatureServer/0"
LAKE_FAILED = []
LAKE_RPT = "https://c.lakecountyfl.gov/offices/building_services/permit_activity_reports/permits_issued_by_type.aspx?mylakefl=true"
NEW_SFR = re.compile(r"(?:new|construct|erect)[^|]{0,40}(?:single[\s-]?family|sfr|sfh|residence|dwelling)|single[\s-]?family (?:residence|home|dwelling)|^sfr\b|new sfr", re.I)

def D(s):
    s = str(s).strip()
    for f in ("%m/%d/%Y", "%m/%Y", "%Y-%m-%d"):
        try: return dt.datetime.strptime(s, f).date()
        except ValueError: pass
    raise ValueError("bad date " + s)

def DS(s):
    try: return D(str(s).split(" ")[0])
    except Exception: return None

def F(v):
    try:
        f = float(str(v).replace(",", "").replace("$", "")); return f if f == f and f > 0 else None
    except Exception: return None

def main():
    from core.job import Job, safe
    job = Job.from_argv(); m = job.manifest or json.load(open(os.path.join(HERE, "manifest.json")))
    county = m["county"]; C = CFG[county]; inp = job.inputs
    B.PROXY = job.d.get("proxy") or None; B.LOG = job.log
    today = dt.date.today()
    try:
        d1 = D(inp.get("date_to") or today.strftime("%m/%d/%Y")); d0 = D(inp.get("date_from") or (d1 - dt.timedelta(days=89)).strftime("%m/%d/%Y"))
        if d1 > today: job.log(f"date_to {d1} is in the future - using today {today}"); d1 = today
        if d0 > d1: raise ValueError(f"date_from {d0} is after date_to {d1}")
        if (d1 - d0).days > 730: raise ValueError("date range longer than 2 years - split it into smaller runs")
        deed_days = int(str(inp.get("deed_days") or 90).strip())
        if not 1 <= deed_days <= 730: raise ValueError("deed_days must be 1-730")
        top_n = int(str(inp.get("top_buyers") or 60).strip())
    except (ValueError, TypeError) as e:
        job.log(f"BAD INPUT: {e}. Dates must be mm/dd/yyyy."); return job.finish(1, f"BAD INPUT: {e}")
    want = inp.get("sources") or list(C["permit_sources"])
    if isinstance(want, str): want = [x.strip() for x in want.split(",") if x.strip()]
    bad = [w for w in want if w not in C["permit_sources"]]
    if bad: job.log(f"unknown source(s) ignored: {bad}"); want = [w for w in want if w in C["permit_sources"]] or list(C["permit_sources"])
    job.log(f"fetch layer: {B.rl_fetch.BACKEND}")
    do_details = str(inp.get("details", True)).lower() not in ("false", "0", "no")
    do_sunbiz = str(inp.get("sunbiz", True)).lower() not in ("false", "0", "no")
    base = job.d["lead_base"]; os.makedirs(base, exist_ok=True)
    cache = os.path.join(job.run_dir, "cache"); os.makedirs(cache, exist_ok=True)
    blocked, permits, deeds, missing, errors = [], [], [], [], []
    job.log(f"{county}: permits {d0}..{d1}, deeds last {deed_days} days, sources={want}")

    # ---------------- 1. PERMITS from the actual portals
    for label in want:
        src = C["permit_sources"].get(label, label)
        try:
            if src == "capecoral":
                df = B.arcgis(CC_URL, f"Work_Class='BLD - Single Family' AND APPLYDATE >= DATE '{d0:%Y-%m-%d}' AND APPLYDATE < DATE '{d1 + dt.timedelta(days=1):%Y-%m-%d}'")
                df = df[df.get("STATUS", "") != "Void"] if len(df) else df
                for r in df.to_dict("records"):
                    permits.append({"source": "City of Cape Coral EnerGov feed", "portal_url": CC_URL, "permit_no": r.get("PERMITNUMBER", ""),
                        "applied": B.ms2date(r.get("APPLYDATE")), "issued": B.ms2date(r.get("ISSUEDATE")), "status": r.get("STATUS", ""),
                        "record_type": r.get("Work_Class", ""), "description": r.get("Permit_Type", ""), "address": r.get("Site_Address", ""),
                        "zip": str(r.get("MAIN_SITE_Zip") or "")[:5], "parcel": r.get("Strap", ""), "owner": r.get("OWNER_NAME", ""),
                        "contractor_company": r.get("company_name", ""), "contractor_person": r.get("contractor", ""), "license_no": "",
                        "applicant": "", "value": r.get("Permit_Value", ""), "phones": "", "emails": "", "subdivision": "", "detail_url": "",
                        "_raw": r})
                job.log(f"  Cape Coral feed: {len(df)} new SFR permits")
            elif src == "leeco":
                n0 = len(permits); chunks = list(B.daterange_chunks(d0, d1, 7)); fails_row = 0
                for i, (a, b) in enumerate(chunks):
                    cf = os.path.join(cache, f"leeco_{a:%Y%m%d}.csv")
                    try:
                        if os.path.exists(cf): ex = pd.read_csv(cf, dtype=str) if os.path.getsize(cf) > 2 else pd.DataFrame()
                        else:
                            ex = B.aca_export("LEECO", "Permitting", a.strftime("%m/%d/%Y"), b.strftime("%m/%d/%Y")); ex.to_csv(cf + ".part", index=False); os.replace(cf + ".part", cf); time.sleep(1.5)
                    except KeyboardInterrupt:
                        raise
                    except Exception as e:
                        fails_row += 1
                        if (isinstance(e, B.rl_fetch.Blocked) and i == 0) or fails_row >= 3: raise
                        missing.append(f"LEECO week {a}"); job.log(f"   LEECO week {a}..{b} failed (Resume retries): {str(e)[:120]}")
                        if os.path.exists(cf): os.remove(cf)
                        continue
                    fails_row = 0
                    job.progress(i + 1, len(chunks), f"LEECO export {a}..{b}: {len(ex)} records")
                    if not len(ex) or "Record Number" not in ex.columns: continue
                    ex = ex.fillna("")
                    if "Description" not in ex.columns: ex["Description"] = ""
                    sel = ex[ex["Record Number"].str.match(r"^RES\d{4}-\d+$") & ex["Description"].str.contains(NEW_SFR.pattern, flags=re.I, regex=True)]
                    for r in sel.to_dict("records"):
                        mz = re.search(r"FL (\d{5})", r.get("Address", ""))
                        permits.append({"source": "Lee County Accela (LEECO)", "portal_url": f"{B.ACA}/LEECO/Cap/CapHome.aspx?module=Permitting",
                            "permit_no": r["Record Number"], "applied": "", "issued": "", "status": r.get("Status", ""), "record_type": "",
                            "description": r.get("Description", ""), "address": r.get("Address", ""), "zip": mz.group(1) if mz else "",
                            "parcel": "", "owner": "", "contractor_company": "", "contractor_person": "", "license_no": "", "applicant": "",
                            "value": "", "phones": "", "emails": "", "subdivision": "", "detail_url": "", "_week": f"{a:%m/%d/%Y}-{b:%m/%d/%Y}"})
                todo = permits[n0:]
                job.log(f"  LEECO: {len(todo)} new SFR permits; details={'on' if do_details else 'off'}")
                if do_details:
                    det_blocks = 0
                    for i, p in enumerate(todo):
                        jf = os.path.join(cache, "d_" + p["permit_no"] + ".json"); hf = jf[:-5] + ".html"
                        d = None
                        if os.path.exists(jf):
                            try: d = json.load(open(jf, encoding="utf-8"))
                            except Exception: d = None
                        if d is None:
                            try:
                                u, h, d = B.aca_detail("LEECO", "Permitting", p["permit_no"])
                                with open(hf, "w", encoding="utf-8") as fo: fo.write(h)
                                with open(jf + ".part", "w", encoding="utf-8") as fo: json.dump(d, fo)
                                os.replace(jf + ".part", jf); time.sleep(B.UA_SLEEP)
                            except KeyboardInterrupt:
                                raise
                            except Exception as e:
                                missing.append(p["permit_no"]); job.log(f"   detail fail {p['permit_no']}: {str(e)[:80]}")
                                if isinstance(e, B.rl_fetch.Blocked):
                                    det_blocks += 1
                                    if det_blocks >= 3:
                                        rest = [q["permit_no"] for q in todo[i + 1:]]; missing.extend(rest)
                                        job.log(f"   LEECO is rate-limiting (429/403) - stopped details; {len(rest)} left for Resume later (wait 20-30 min)"); break
                                continue
                        p.update({k: d.get(k, "") for k in ("parcel", "subdivision", "value", "record_type", "license_no", "contractor_company", "contractor_person", "applicant", "phones", "emails", "detail_url")})
                        p["applicant_company"] = d.get("applicant_company", ""); p["_html"] = hf
                        if i % 10 == 0: job.progress(i + 1, len(todo), f"LEECO details {i+1}/{len(todo)}")
            elif src == "lakeco":
                permits += lake_permits(job, d0, d1, cache)
                missing += ["Lake chunk " + x for x in LAKE_FAILED]
        except KeyboardInterrupt:
            raise
        except Exception as e:
            blocked.append(f"{label}: {str(e)[:160]}"); job.log(f"  BLOCKED {label}: {str(e)[:300]}")
    def _clean(v):
        if v is None or (isinstance(v, float) and v != v): return ""
        return v
    for p in permits:
        for k in list(p):
            if not k.startswith("_"): p[k] = _clean(p[k])
            if k not in ("_raw", "_html", "_block", "_week", "value", "lot_price", "lot_sqft", "lot_acres") and not k.startswith("_") and not isinstance(p[k], str): p[k] = str(p[k])
    job.log(f"permits total {len(permits)}")

    # ---------------- 2. parcel / sales join + 3. recent vacant-lot DEEDS to entities
    sales_src = ""
    if C.get("gis"):
        try:
            straps = sorted({p["parcel"] for p in permits if p.get("parcel")})
            pj = []
            for i in range(0, len(straps), 150):
                q = "STRAP IN (%s)" % ",".join("'%s'" % s for s in straps[i:i+150])
                pj.append(B.arcgis(C["gis"], q, "STRAP,O_NAME,O_ADDR1,O_CITY,O_STATE,SITECITY,SITEZIP,STATEDAREA_SQFT,GISACRES,LEGAL,S_1DATE,S_1AMOUNT,S_1VI,S_1OR_NUM,S_2DATE,S_2AMOUNT,S_2VI,S_2OR_NUM,S_3DATE,S_3AMOUNT,S_3VI,S_3OR_NUM"))
            pj = pd.concat(pj) if pj else pd.DataFrame()
            par = {r["STRAP"]: r for r in pj.to_dict("records")} if len(pj) else {}
            for p in permits:
              try:
                  r = par.get(p.get("parcel"))
                  if not r: continue
                  p["lot_sqft"] = r.get("STATEDAREA_SQFT") or ""; p["lot_acres"] = r.get("GISACRES") or ""
                  p["owner_now"] = r.get("O_NAME", ""); p["subdivision"] = p.get("subdivision") or (r.get("LEGAL") or "")[:60]
                  for k in ("1", "2", "3"):
                      if r.get(f"S_{k}VI") == "V" and (r.get(f"S_{k}AMOUNT") or 0) >= 1000:
                          p["lot_buy_date"] = B.ms2date(r.get(f"S_{k}DATE")); p["lot_price"] = r.get(f"S_{k}AMOUNT"); p["lot_deed_or"] = r.get(f"S_{k}OR_NUM", ""); p["lot_buyer"] = r.get("O_NAME") if k == "1" else ""
                          break
              except Exception as e:
                errors.append(f"permit {p.get('permit_no')} parcel join: {str(e)[:120]}"); job.log(f"  skipped permit {p.get('permit_no')} parcel join: {str(e)[:120]}")
            since = today - dt.timedelta(days=deed_days)
            dd = B.arcgis(C["gis"], f"S_1VI='V' AND S_1AMOUNT>=1000 AND S_1DATE >= DATE '{since:%Y-%m-%d}'",
                          "STRAP,O_NAME,O_ADDR1,O_CITY,O_STATE,O_ZIP,SITEADDR,SITECITY,SITEZIP,STATEDAREA_SQFT,GISACRES,LEGAL,S_1DATE,S_1AMOUNT,S_1TC,S_1TOC,S_1OR_NUM")
            sales_src = C["gis"] + " (S_1 = most recent recorded sale, vacant at sale)"
            if len(dd):
                dd["n_on_deed"] = dd.groupby("S_1OR_NUM").STRAP.transform("count")
                for r in dd.to_dict("records"):
                  try:
                    cls = B.classify(r.get("O_NAME"))
                    if cls in ("individual", "gov/nonprofit", "unknown"): continue
                    deeds.append({"source": "Lee County GIS parcel layer (Property Appraiser sales)", "portal_url": C["gis"], "parcel": r["STRAP"],
                        "buyer": r["O_NAME"], "deed_date": B.ms2date(r["S_1DATE"]), "price": r["S_1AMOUNT"], "parcels_on_deed": r["n_on_deed"],
                        "price_per_lot": round(r["S_1AMOUNT"] / max(1, r["n_on_deed"]), 0), "or_instrument": r["S_1OR_NUM"], "qual_code": r.get("S_1TC", ""),
                        "zip": r.get("SITEZIP", ""), "city": r.get("SITECITY", ""), "lot_sqft": r.get("STATEDAREA_SQFT", ""), "lot_acres": r.get("GISACRES", ""),
                        "legal": (r.get("LEGAL") or "")[:80], "buyer_mailing": ", ".join(str(r.get(k) or "") for k in ("O_ADDR1", "O_CITY", "O_STATE", "O_ZIP"))})
                  except Exception as e:
                    errors.append(f"deed {r.get('STRAP')}: {e}")
            job.log(f"deeds: {len(deeds)} vacant-lot sales to entities since {since}")
        except Exception as e:
            blocked.append(f"County GIS sales layer: {str(e)[:160]}"); job.log(f"  GIS BLOCKED {e}")
    else:
        try:
            deeds, sales_src = dor_deeds(job, C["dor_no"], permits, deed_days, cache)
        except Exception as e:
            blocked.append(f"FL DOR roll files: {str(e)[:160]}"); job.log(f"  DOR failed {e}")

    # ---------------- 4. group by buyer entity
    owner2builder = {}
    for p in permits:
      try:
          b = p.get("contractor_company") or p.get("applicant_company") or ""
          for o in (p.get("owner"), p.get("owner_now")):
              if b and o and B.classify(o) not in ("individual",):
                  owner2builder.setdefault(B.key(o), {}).setdefault(B.norm(b), 0); owner2builder[B.key(o)][B.norm(b)] += 1
      except Exception as e:
        errors.append(f"permit {p.get('permit_no')} alias: {str(e)[:120]}")
    o2b = {k: max(v, key=v.get) for k, v in owner2builder.items()}
    buyers = {}
    def get(name):
        k = B.key(name)
        if k not in buyers: buyers[k] = {"buyer": B.norm(name), "aliases": set(), "permits": [], "deeds": [], "licenses": set(), "phones": set(), "emails": set(), "people": set()}
        return buyers[k]
    for p in permits:
      try:
          name = p.get("contractor_company") or p.get("applicant_company") or p.get("owner") or ""
          if not name: continue
          if B.classify(name) == "individual" and p.get("owner") and B.classify(p["owner"]) != "individual": name = p["owner"]
          b = get(name); b["permits"].append(p)
          for o in (p.get("owner"), p.get("applicant_company")):
              if o and B.key(o) != B.key(name): b["aliases"].add(B.norm(o))
          if p.get("license_no"): b["licenses"].add(p["license_no"])
          for x in (p.get("phones") or "").split("; "):
              if x: b["phones"].add(x)
          for x in (p.get("emails") or "").split("; "):
              if x: b["emails"].add(x)
          if p.get("contractor_person"): b["people"].add(p["contractor_person"].title())
      except Exception as e:
        errors.append(f"permit {p.get('permit_no')} grouping: {str(e)[:120]}")
    for d in deeds:
      try:
          name = o2b.get(B.key(d["buyer"]), d["buyer"]); b = get(name); b["deeds"].append(d)
          if B.key(d["buyer"]) != B.key(name): b["aliases"].add(B.norm(d["buyer"]))
      except Exception as e:
        errors.append(f"deed {d.get('parcel')} grouping: {str(e)[:120]}")
    span = max(1, (d1 - d0).days + 1)
    rows = []
    for k, b in buyers.items():
      try:
          P, Dd = b["permits"], b["deeds"]
          names = [b["buyer"]] + sorted(b["aliases"])
          clss = [B.classify(n) for n in names]
          cls = "national" if "national" in clss else ("landbank/BTR/iBuyer" if any(c.startswith("landbank") for c in clss) else clss[0])
          ann = len(P) * 365.0 / span if P else len(Dd) * 365.0 / deed_days
          prices = [v for v in [F(x.get("price_per_lot")) for x in Dd] + [F(p.get("lot_price")) for p in P] if v]
          sizes = [v for v in [F(x.get("lot_sqft")) for x in Dd] + [F(p.get("lot_sqft")) for p in P] if v]
          zips = pd.Series([x.get("zip") for x in P + Dd if x.get("zip")]).value_counts()
          subs = pd.Series([re.sub(r"\s+(LOT|BLK|BLOCK|PB|UNIT \d+ BLK).*$", "", str(x.get("subdivision") or x.get("legal") or ""))[:40] for x in P + Dd if (x.get("subdivision") or x.get("legal"))]).value_counts()
          dates = [y for y in (DS(x) for x in [p.get("applied") or p.get("issued") for p in P] + [d["deed_date"] for d in Dd] if x) if y]
          rows.append({"buyer": b["buyer"], "buyer_key": k, "tier": B.tier(cls, ann), "class": cls,
              "type_guess": "builder" if (P or re.search(B.BUILDERISH, " ".join(names))) else "lot investor/holder",
              "permits_in_range": len(P), "lot_deeds_last_%dd" % deed_days: len(Dd), "est_annual_activity": round(ann, 1),
              "last_activity": max(dates).strftime("%m/%d/%Y") if dates else "", "top_zips": ", ".join(zips.index[:5]),
              "subdivisions": "; ".join(subs.index[:5]), "median_lot_price_paid": round(pd.Series(prices).median()) if prices else "",
              "lot_price_range": f"{int(min(prices)):,}-{int(max(prices)):,}" if prices else "", "median_lot_sqft": round(pd.Series(sizes).median()) if sizes else "",
              "license_no": "; ".join(sorted(b["licenses"])), "contact_people": "; ".join(sorted(b["people"]))[:200],
              "phones": "; ".join(sorted(b["phones"])), "emails": "; ".join(sorted(b["emails"])), "entities_aliases": "; ".join(sorted(b["aliases"]))[:400],
              "sunbiz_status": "", "sunbiz_doc": "", "principals": "", "registered_agent": "", "sunbiz_url": "", "folder": "", "_b": b})
      except Exception as e:
        errors.append(f"buyer {k}: {str(e)[:120]}"); job.log(f"  skipped buyer {k}: {str(e)[:120]}")
    rows.sort(key=lambda r: (r["tier"] != "SMALL/MID - CALL FIRST", -(r["permits_in_range"] + r["lot_deeds_last_%dd" % deed_days])))
    rows = [r for r in rows if r["class"] not in ("individual", "gov/nonprofit", "unknown") or r["permits_in_range"] >= 3]

    # ---------------- 5. Sunbiz + per-buyer folders
    sb_blocked = 0
    for i, r in enumerate(rows):
      try:
          b = r.pop("_b"); folder = os.path.join(base, "%s__%s" % (safe(r["buyer"], 60), county.upper())); os.makedirs(folder, exist_ok=True); r["folder"] = folder
          if do_sunbiz and i < top_n and r["class"] == "entity" and sb_blocked < 3:
              sj = os.path.join(folder, "sunbiz.json")
              sb = {}
              if os.path.exists(sj):
                  try: sb = json.load(open(sj, encoding="utf-8"))
                  except Exception: sb = {}
              if sb.get("status") not in ("OK", "NOT FOUND"):
                  sb = B.sunbiz(r["buyer"]); time.sleep(B.UA_SLEEP)
                  if sb.get("html"): open(os.path.join(folder, "%s__01_SUNBIZ_DETAIL.html" % safe(r["buyer"], 40)), "w", encoding="utf-8").write(sb.pop("html"))
                  json.dump(sb, open(sj, "w"), indent=1)
              if str(sb.get("status", "")).startswith("BLOCKED"): sb_blocked += 1
              r.update({"sunbiz_status": sb.get("status", ""), "sunbiz_doc": sb.get("doc_number", ""), "principals": sb.get("principals", ""), "registered_agent": sb.get("registered_agent", ""), "sunbiz_url": sb.get("url", "")})
          elif do_sunbiz and sb_blocked >= 3 and r["class"] == "entity" and i < top_n:
              r["sunbiz_status"] = "SKIPPED (Sunbiz blocked this session)"
          P = [{k: v for k, v in p.items() if not k.startswith("_")} for p in b["permits"]]
          B.write_csv(os.path.join(folder, "PERMITS.csv"), P); B.write_csv(os.path.join(folder, "DEEDS.csv"), b["deeds"])
          n = 2; have = os.listdir(folder)
          for p in sorted(b["permits"], key=lambda x: str(x.get("permit_no"))):
              pn = safe(p["permit_no"], 30)
              if any(f.startswith(pn + "__") for f in have): n += 1; continue
              if p.get("_html") and os.path.exists(p["_html"]):
                  dst = os.path.join(folder, "%s__%02d_PERMIT_DETAIL.html" % (pn, n)); n += 1
                  with open(p["_html"], encoding="utf-8") as fi, open(dst, "w", encoding="utf-8") as fo: fo.write(fi.read())
              elif p.get("_raw") is not None or p.get("_block"):
                  dst = os.path.join(folder, "%s__%02d_PERMIT_RECORD.%s" % (pn, n, "json" if p.get("_raw") is not None else "html")); n += 1
                  with open(dst, "w", encoding="utf-8") as fo: fo.write(json.dumps(p["_raw"], default=str, indent=1) if p.get("_raw") is not None else p["_block"])
          with open(os.path.join(folder, "BUYER_SUMMARY.md"), "w", encoding="utf-8") as f:
              f.write(f"# {r['buyer']}  ({county} County, {r['tier']})\n\n")
              for k in ("type_guess", "permits_in_range", "lot_deeds_last_%dd" % deed_days, "last_activity", "top_zips", "subdivisions", "median_lot_price_paid", "lot_price_range", "median_lot_sqft", "license_no", "contact_people", "phones", "emails", "entities_aliases", "principals", "registered_agent", "sunbiz_url"):
                  f.write(f"- **{k}**: {r.get(k, '')}\n")
              f.write("\n## Questions to ask\n" + "".join(f"- {q} ({h})\n" for q, h in B.BUYER_QUESTIONS))
          B.write_csv(os.path.join(folder, "CONTACTS.csv"), [{"name": r["buyer"], "role": "buyer entity", "phone": r["phones"], "email": r["emails"], "address": "", "source_doc": "permit records"}] +
                      [{"name": x, "role": "contractor/qualifier", "phone": "", "email": "", "address": "", "source_doc": "permit licensed professional"} for x in r["contact_people"].split("; ") if x])
          json.dump({k: v for k, v in r.items()}, open(os.path.join(folder, "buyer.json"), "w"), indent=1, default=str)
          job.progress(i + 1, len(rows), "buyer folders")
      except Exception as e:
        errors.append(f"buyer folder {r.get('buyer')}: {str(e)[:120]}"); job.log(f"  skipped buyer folder {r.get('buyer')}: {str(e)[:120]}")
    # ---------------- 6. workbook + master
    out = os.path.join(base, f"BUYERS_{county.upper()}.xlsx")
    R = pd.DataFrame(rows)
    Pdf = pd.DataFrame([{k: v for k, v in p.items() if not k.startswith("_")} for p in permits]); Ddf = pd.DataFrame(deeds)
    src = pd.DataFrame({"item": ["county", "permit window", "deed window", "permit sources", "sales/deed source", "not covered", "blocked / failed", "permit details missing (rerun = Resume)", "generated"],
        "value": [county, f"{d0}..{d1}", f"last {deed_days} days", "; ".join(want), sales_src, C["not_covered"], " | ".join(blocked) or "none", ", ".join(missing) or "none", time.strftime("%Y-%m-%d %H:%M")]})
    if not len(R): R = pd.DataFrame(columns=["buyer", "buyer_key", "tier", "class", "permits_in_range"])
    def _write(path):
      with pd.ExcelWriter(path, engine="openpyxl") as w:
        (R[R.tier == "SMALL/MID - CALL FIRST"] if len(R) else R).to_excel(w, sheet_name="CALL_FIRST_SMALL_MID", index=False)
        R.to_excel(w, sheet_name="ALL_BUYERS", index=False)
        (R[R.tier.isin(["NATIONAL", "LANDBANK/BTR", "LARGE LOCAL"])] if len(R) else R).to_excel(w, sheet_name="NATIONAL_LARGE", index=False)
        Pdf.to_excel(w, sheet_name="PERMITS_RAW", index=False); Ddf.to_excel(w, sheet_name="DEEDS_RAW", index=False)
        pd.DataFrame(B.BUYER_QUESTIONS, columns=["question", "what to capture"]).to_excel(w, sheet_name="BUYER_QUESTIONS", index=False)
        src.to_excel(w, sheet_name="SOURCES", index=False)
    tmp = out[:-5] + ".~tmp.xlsx"; _write(tmp)
    try:
        os.replace(tmp, out)
    except PermissionError:
        alt = out[:-5] + time.strftime("_NEW_%H%M%S.xlsx"); os.replace(tmp, alt)
        job.log(f"{os.path.basename(out)} is open in Excel - saved this run as {os.path.basename(alt)} instead"); out = alt
    try:
        master(job, R, county)
    except Exception as e:
        errors.append(f"master: {e}"); job.log(f"  BUYERS_MASTER update failed: {str(e)[:160]}")
    with open(os.path.join(job.run_dir, "buyers.jsonl"), "w", encoding="utf-8") as f:
        for r in rows: f.write(json.dumps(r, default=str) + "\n")
    summ = f"{county}: {len(permits)} SFR permits, {len(deeds)} lot deeds to entities, {len(rows)} buyers ({(R.tier=='SMALL/MID - CALL FIRST').sum() if len(R) else 0} small/mid). Workbook: {out}"
    job.log(summ)
    if errors:
        with open(os.path.join(job.run_dir, "record_errors.log"), "w", encoding="utf-8") as f: f.write("\n".join(errors))
        job.log(f"{len(errors)} record(s) skipped with errors - see record_errors.log")
    if not permits and not deeds and not blocked: summ = f"{county}: no permits and no lot deeds found for {d0}..{d1} (zero results - try a wider date range). " + summ
    walls = [x for x in blocked if re.search(r"HTTP 40[13]|HTTP 429|captcha|cloudflare|bot", x, re.I)]
    net = [x for x in blocked if re.search(r"curl: \((?:5|6|7|28|35|52|56)\)|timed? ?out|connect|resolve|network|proxy", x, re.I)]
    if blocked and not permits and not deeds:
        code = 2 if walls else (4 if net else 3)
        if net and not walls: summ = "NETWORK/PORTAL UNREACHABLE - check the internet connection (or proxy in config.json), then Resume. " + summ
    elif blocked or missing: code = 4
    else: code = 0
    return job.finish(code, summ + (" | BLOCKED: " + " | ".join(blocked) if blocked else "") + (" | details missing: %d (Resume)" % len(missing) if missing else "") + (" | skipped records: %d" % len(errors) if errors else ""), workbook=out)

def master(job, R, county):
    """READYLAND\\LEADS\\BUYERS_MASTER.xlsx, one row per county+buyer; user columns preserved."""
    p = os.path.join(job.d["leads_root"], "BUYERS_MASTER.xlsx"); keep = ["call_status", "notes", "assigned_to", "last_called"]
    new = R.drop(columns=[c for c in R.columns if c.startswith("_")], errors="ignore").copy(); new.insert(0, "county", county)
    new["id"] = new.county + "|" + new.buyer_key; new["run"] = job.d.get("run_label", "")
    if os.path.exists(p):
        try:
            old = pd.read_excel(p, sheet_name="MASTER_BUYERS", dtype=str)
        except Exception:
            old = pd.DataFrame()
        if len(old):
            u = old.set_index("id")[[c for c in keep if c in old.columns]] if "id" in old.columns else None
            old = old[~old.id.isin(new.id)]
            if "run" in old.columns:  # same county + same run re-pulled: drop rows that no longer appear, unless the user worked them
                worked = old[[c for c in keep if c in old.columns]].fillna("").astype(str).apply(lambda r: "".join(r).strip() != "", axis=1) if any(c in old.columns for c in keep) else False
                stale = (old.county == county) & (old.run.fillna("") == new["run"].iloc[0] if len(new) else False) & ~worked
                old = old[~stale]
            if u is not None:
                for c in u.columns: new[c] = new.id.map(u[c]).fillna("")
            new = pd.concat([old, new], ignore_index=True)
    for c in keep:
        if c not in new.columns: new[c] = ""
    try:
        with pd.ExcelWriter(p, engine="openpyxl") as w:
            new.to_excel(w, sheet_name="MASTER_BUYERS", index=False)
            pd.DataFrame(B.BUYER_QUESTIONS, columns=["question", "what to capture"]).to_excel(w, sheet_name="BUYER_QUESTIONS", index=False)
    except PermissionError:
        job.log("BUYERS_MASTER.xlsx is open in Excel - close it and Resume to update the master")

def read_lake_csv(path, log=print):
    """The Lake export does not quote commas inside free-text fields. Repair rows with extra fields by
    merging them into the free-text column that makes the row line up; rows that cannot be repaired are
    logged and skipped (never fatal)."""
    import csv as _csv
    with open(path, newline="", encoding="utf-8", errors="replace") as fh: rows = list(_csv.reader(fh))
    if not rows: return pd.DataFrame()
    hdr = [h.strip() for h in rows[0]]; n = len(hdr); good = []
    free = [c for c in ("JOB_DESC", "ADDR", "OWN_NAME", "DBA", "NAME", "APPL_NAME", "MAIL_ADDR", "SUBDIV_NAME", "FCC_DESC") if c in hdr]
    def ok(r):
        d = dict(zip(hdr, r))
        return bool(re.match(r"^\s*\d{1,2}/\d{1,2}/\d{4}", d.get("APPL_DATE", ""))) and re.sub(r"[\s$,.]", "", d.get("JOB_VALUE", "0") or "0").isdigit()
    for ln, r in enumerate(rows[1:], 2):
        if not any(x.strip() for x in r): continue
        if len(r) == n: good.append(r); continue
        fixed = None
        if len(r) > n:
            extra = len(r) - n
            for c in free:
                i = hdr.index(c); cand = r[:i] + [",".join(r[i:i + extra + 1])] + r[i + extra + 1:]
                if ok(cand): fixed = cand; break
        elif len(r) < n:
            cand = r + [""] * (n - len(r)); fixed = cand if ok(cand) else None
        if fixed: good.append(fixed)
        else: log(f"  skipped unreadable Lake row {ln} in {os.path.basename(path)} ({len(r)} fields)")
    return pd.DataFrame(good, columns=hdr).fillna("")

def lake_permits(job, d0, d1, cache):
    """Lake County Building Services 'Permits Issued by Type' report (SF + SA) by application date.
    Uses the portal's own 'Export To CSV' (contractor DBA, state license, phone, owner, folio, alt key, subdivision, value).
    Site is behind Cloudflare -> Scrapling StealthyFetcher (solve_cloudflare) via rl_fetch.browser_run; camoufox fallback.
    Each 31-day chunk is cached; a failed chunk is skipped (logged) and retried on Resume."""
    out = []
    chunks = list(B.daterange_chunks(d0, d1, 31))
    cf = lambda a: os.path.join(cache, f"lake_{a:%Y%m%d}.csv")
    need = [c for c in chunks if not os.path.exists(cf(c[0]))]
    if need:
        def act(pg):
            for i, (a, b) in enumerate(need):
                try:
                    if i or "listPermitType" not in pg.content(): pg.goto(LAKE_RPT, timeout=90000)
                    pg.wait_for_selector("select[name=listPermitType]", timeout=90000)
                    pg.select_option("select[name=listPermitType]", ["SF", "SA"]); pg.check("#rblSearchBy_0")
                    pg.fill("input[name=txtStartDate]", a.strftime("%m/%d/%Y")); pg.fill("input[name=txtEndDate]", b.strftime("%m/%d/%Y"))
                    pg.click("input[name=btnSearch]"); pg.wait_for_load_state("networkidle", timeout=180000); time.sleep(2)
                    if "lbExcelExport" not in pg.content():
                        open(cf(a), "w").close(); job.log(f"  Lake {a}..{b}: no permits"); continue
                    body = pg.inner_text("body")
                    if len(re.findall(r"\b\d{1,2}/\d{1,2}/\d{4}\b", body)) <= 2 or re.search(r"no (records|data|permits)", body, re.I):
                        open(cf(a), "w").close(); job.log(f"  Lake {a}..{b}: no permits"); continue
                    with pg.expect_download(timeout=120000) as dl: pg.click("#lbExcelExport")
                    dl.value.save_as(cf(a) + ".part"); os.replace(cf(a) + ".part", cf(a)); time.sleep(2)
                    job.progress(i + 1, len(need), f"Lake permit export {a}..{b}")
                except Exception as e:
                    job.log(f"  Lake chunk {a}..{b} failed (Resume retries it): {str(e)[:150]}")
            return True
        B.rl_fetch.browser_run(LAKE_RPT, act, headless=not job.d.get("show_browser"), proxy=job.d.get("proxy") or None, log=job.log)
    failed = [f"{a}..{b}" for a, b in chunks if not os.path.exists(cf(a))]
    for a, b in chunks:
        f = cf(a)
        if not os.path.exists(f) or not os.path.getsize(f): continue
        try: df = read_lake_csv(f, job.log)
        except Exception as e: job.log(f"  bad Lake export {f}: {e}"); os.replace(f, f + ".bad"); failed.append(str(a)); continue
        if "PERMIT_NBR" not in df.columns: job.log(f"  Lake export {a} has unexpected columns - deleted, Resume retries"); os.remove(f); failed.append(str(a)); continue
        for r in df.to_dict("records"):
          try:
            r = {k: str(v).strip() for k, v in r.items()}
            sub = re.sub(r"\s*\(PB.*$", "", r.get("SUBDIV_NAME", ""))
            out.append({"source": "Lake County Building Services permit report (CSV export)", "portal_url": LAKE_RPT, "permit_no": r["PERMIT_NBR"],
                "applied": r.get("APPL_DATE", "").split(" ")[0], "issued": r.get("ISSD_DATE", "").split(" ")[0], "status": r.get("STATUS", ""),
                "record_type": r.get("FCC_DESC", "") or r.get("TYPE", ""), "description": r.get("JOB_DESC", ""), "address": re.sub(r"\s+", " ", r.get("ADDR", "")),
                "zip": "", "parcel": r.get("FOLIO_NBR", ""), "alt_key": r.get("ALT_KEY", ""), "owner": r.get("OWN_NAME", ""),
                "contractor_company": r.get("DBA", "") or (r.get("OWN_NAME", "") if r.get("APPL_TYPE") == "OW" else ""), "contractor_person": r.get("NAME", "").title(),
                "license_no": r.get("STATE_NBR", ""), "applicant": r.get("APPL_NAME", ""), "applicant_company": "",
                "value": r.get("JOB_VALUE", ""), "phones": "; ".join(B.phones(r.get("PHONE", ""))), "emails": "", "subdivision": sub,
                "contractor_mailing": ", ".join(x for x in (r.get("MAIL_ADDR", ""), r.get("MAIL_ADDR_CITY", ""), r.get("MAIL_ADDR_STATE", ""), r.get("MAIL_ADDR_ZIP", "")) if x),
                "detail_url": "", "_raw": r})
          except Exception as e:
            job.log(f"  skipped Lake row {r.get('PERMIT_NBR')}: {str(e)[:100]}")
    out = [p for p in out if p["record_type"].upper().find("SINGLE FAMILY") >= 0 or p["record_type"] in ("SF", "SA")]
    job.log(f"  Lake County report: {len(out)} SF/SA permits")
    if failed:
        if not out: raise B.rl_fetch.Blocked("Lake permit report: no chunk could be exported (" + ", ".join(failed) + ")")
        job.log(f"  Lake chunks not exported this run: {failed} - Resume to fill")
        LAKE_FAILED.extend(failed)
    return out

def dor_deeds(job, cno, permits, deed_days, cache):
    """Official FL DOR NAL+SDF roll files: vacant sales to entities in the newest `deed_days` of the file, and lot price for permit parcels."""
    nal_p, nal_u = B.dor_files("NAL", cno, cache); sdf_p, sdf_u = B.dor_files("SDF", cno, cache)
    nal = B.read_zip_csv(nal_p, ["PARCEL_ID", "ALT_KEY", "OWN_NAME", "OWN_ADDR1", "OWN_CITY", "OWN_STATE", "OWN_ZIPCD", "PHY_ADDR1", "PHY_CITY", "PHY_ZIPCD", "LND_SQFOOT", "S_LEGAL"])
    sdf = B.read_zip_csv(sdf_p); sdf["SALE_PRC"] = pd.to_numeric(sdf.SALE_PRC, errors="coerce")
    sdf["date"] = pd.to_datetime(sdf.SALE_YR + "-" + sdf.SALE_MO.str.zfill(2) + "-01", errors="coerce")
    ob = (sdf.OR_BOOK.fillna("") + "/" + sdf.OR_PAGE.fillna("")).where(sdf.OR_BOOK.notna(), "")
    k = sdf.CLERK_NO.fillna("").where(sdf.CLERK_NO.notna(), ob); sdf["deed_id"] = k.where(k != "/", "")
    k = sdf.deed_id; sdf["n"] = k.map(k.value_counts()); sdf.loc[k == "", "n"] = 1; sdf["per"] = sdf.SALE_PRC / sdf.n
    v = sdf[(sdf.VI_CD == "V") & (sdf.per >= 1000)]
    nal["pid"] = nal.PARCEL_ID.str.replace(r"[^0-9A-Z]", "", regex=True); by_alt = nal.set_index("ALT_KEY")
    vs = v.sort_values("date").drop_duplicates("PARCEL_ID", keep="last").set_index("PARCEL_ID")
    for p in permits:
      try:
        pid = None
        if p.get("alt_key") and p["alt_key"] in by_alt.index: pid = by_alt.loc[p["alt_key"], "PARCEL_ID"]
        if isinstance(pid, pd.Series): pid = pid.iloc[0]
        if pid is None and p.get("parcel"):
            mm = nal[nal.pid == re.sub(r"[^0-9A-Z]", "", p["parcel"])]
            pid = mm.PARCEL_ID.iloc[0] if len(mm) else None
        if pid is not None and pid in vs.index:
            s = vs.loc[pid]; p["lot_price"] = s.per; p["lot_buy_date"] = s.date.strftime("%m/%Y"); p["lot_deed_or"] = s.deed_id
        if pid is not None:
            row = nal[nal.PARCEL_ID == pid].iloc[0]; p["lot_sqft"] = row.LND_SQFOOT; p["owner_now"] = row.OWN_NAME
            p["zip"] = p.get("zip") or str(row.PHY_ZIPCD)[:5]
      except Exception as e:
        job.log(f"  skipped DOR join for permit {p.get('permit_no')}: {str(e)[:100]}")
    maxd = sdf.date.max(); since = maxd - pd.Timedelta(days=deed_days)
    rec = v[v.date > since].merge(nal, on="PARCEL_ID", how="left")
    out = []
    for r in rec.to_dict("records"):
      try:
        if B.classify(r.get("OWN_NAME")) in ("individual", "gov/nonprofit", "unknown"): continue
        out.append({"source": "FL DOR sale data file (SDF) + NAL owner", "portal_url": sdf_u, "parcel": r["PARCEL_ID"], "buyer": r["OWN_NAME"],
            "deed_date": r["date"].strftime("%m/%Y"), "price": r["SALE_PRC"], "parcels_on_deed": r["n"], "price_per_lot": round(r["per"]), "or_instrument": r.get("deed_id") or "",
            "qual_code": r.get("QUAL_CD", ""), "zip": str(r.get("PHY_ZIPCD") or "")[:5], "city": r.get("PHY_CITY", ""), "lot_sqft": r.get("LND_SQFOOT", ""), "lot_acres": "",
            "legal": str(r.get("S_LEGAL") or "")[:80], "buyer_mailing": ", ".join(str(r.get(c) or "") for c in ("OWN_ADDR1", "OWN_CITY", "OWN_STATE", "OWN_ZIPCD"))})
      except Exception as e:
        job.log(f"  skipped DOR sale {r.get('PARCEL_ID')}: {str(e)[:100]}")
    job.log(f"DOR deeds: newest sale month {maxd:%m/%Y}; {len(out)} vacant sales to entities in last {deed_days} days of file")
    return out, f"{sdf_u} + {nal_u} (newest sale month {maxd:%m/%Y}; DOR lags the clerk by 1-3 months)"

def _finish_raw(code, msg):
    try:
        jp = sys.argv[sys.argv.index("--job") + 1]; rd = json.load(open(jp, encoding="utf-8"))["run_dir"]
        with open(os.path.join(rd, "result.json"), "w", encoding="utf-8") as f: json.dump({"code": code, "leads": 0, "summary": msg, "finished": time.strftime("%Y-%m-%d %H:%M:%S")}, f, indent=1)
        with open(os.path.join(rd, "events.jsonl"), "a", encoding="utf-8") as f: f.write(json.dumps({"t": "done", "code": code, "summary": msg}) + "\n")
    except Exception:
        pass

if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except KeyboardInterrupt:
        print("\nStopped (Ctrl+C). Everything fetched so far is cached - choose 'Resume last run' to continue.")
        _finish_raw(4, "stopped by user (Ctrl+C) - Resume to continue"); sys.exit(4)
    except Exception as e:
        traceback.print_exc(); _finish_raw(1, "crashed: %s" % str(e)[:200]); sys.exit(1)
