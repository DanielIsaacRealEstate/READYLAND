"""READYLAND engine: stale / expired LAND listings (read-only).

Pulls vacant-land listings for a Florida county from Zillow + LandWatch through the shared
Scrapling fetch layer (core.fetch: Scrapling Fetcher -> StealthyFetcher -> Camoufox) and
tries Realtor.com + Redfin the same way (they are logged + skipped when they show a bot
wall - captchas are never solved). Keeps listings that are stale: days on market >= min_dom,
2+ price cuts, or expired / withdrawn / relisted (import mode). Adds the owner from the
FL statewide cadastral (DOR roll, point lookup at the listing's lat/lon - same source the
user's own parcel tools use) and the FEMA flood zone.

Per listing: LEADS\\<COUNTY>\\LISTINGS_STALE\\<RUN>\\<OWNER>__<Z|LW id>\\ with the listing page(s),
owner record and flood record, plus a MASTER_LEADS.xlsx row. Per county:
LEADS\\<COUNTY>\\LISTINGS_STALE\\LISTINGS_STALE_<COUNTY>.xlsx (Listings + Agents tabs).
"""
import os, sys, re, json, time, csv, datetime, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
FL_COUNTIES = ["Lee", "Lake", "Duval", "Brevard", "Charlotte", "Hernando", "Seminole", "Volusia",
               "Hillsborough", "Pasco", "Polk", "Pinellas", "Marion", "Citrus"]
CADASTRAL = "https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/Florida_Statewide_Cadastral/FeatureServer/0/query"
FEMA = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
OWN_FIELDS = "CO_NO,PARCEL_ID,OWN_NAME,OWN_ADDR1,OWN_ADDR2,OWN_CITY,OWN_STATE,OWN_ZIPCD,PHY_ADDR1,PHY_ZIPCD,ASMNT_YR,LND_SQFOOT,JV,LND_VAL,DOR_UC"
ZFS = {"sortSelection": {"value": "globalrelevanceex"}, "isSingleFamily": {"value": False}, "isTownhouse": {"value": False},
       "isMultiFamily": {"value": False}, "isCondo": {"value": False}, "isApartment": {"value": False},
       "isManufactured": {"value": False}, "isApartmentOrCondo": {"value": False}}
ZCUTS = [0, 10000, 20000, 30000, 45000, 60000, 80000, 100000, 150000, 250000, 500000, 1000000, 100000000]
ZMAX = 800          # Zillow shows at most 20 pages x 41
TODAY = datetime.date.today()
ESTATE = re.compile(r"\b(ESTATE|EST OF|HEIRS?|DECEASED|DEC'?D|PERS(ONAL)? REP|LIFE EST(ATE)?)\b")
TRUST = re.compile(r"\b(TRUST|TRUSTEES?|TRS|TR|REV(OCABLE)? LIV(ING)?|LIVING TR)\b")
EXPIRED_WORDS = ("expired", "withdrawn", "relist", "off market", "cancel")


class Stop(Exception):
    """Whole source unusable right now (bot wall)."""


# ----------------------------------------------------------------- helpers
def find(o, k):
    if isinstance(o, dict):
        if k in o:
            return o
        for v in o.values():
            r = find(v, k)
            if r is not None:
                return r
    elif isinstance(o, list):
        for v in o:
            r = find(v, k)
            if r is not None:
                return r
    return None


def next_data(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html or "", re.S)
    return json.loads(m.group(1)) if m else None


def lw_json(html, key):
    i = (html or "").find('"%s"' % key)
    if i < 0:
        return None
    a = html.rfind("<script", 0, i)
    b = html.find("</script>", i)
    blob = html[html.find(">", a) + 1:b]
    try:
        return find(json.loads(blob[blob.find("{"):]), key)
    except Exception:
        return None


def norm_addr(a):
    a = " " + re.sub(r"[^A-Z0-9 ]", " ", (a or "").upper())
    for k, v in ((" STREET", " ST"), (" AVENUE", " AVE"), (" ROAD", " RD"), (" DRIVE", " DR"), (" BOULEVARD", " BLVD"),
                 (" COURT", " CT"), (" LANE", " LN"), (" PLACE", " PL"), (" TERRACE", " TER"), (" CIRCLE", " CIR"),
                 (" PARKWAY", " PKWY"), (" NORTH", " N"), (" SOUTH", " S"), (" EAST", " E"), (" WEST", " W"),
                 (" HIGHWAY", " HWY"), (" TRAIL", " TRL")):
        a = re.sub(k + r"\b", v, a)
    return re.sub(r"\s+", " ", a).strip()


def num(x, default=0.0):
    try:
        if x is None or x == "":
            return default
        return float(re.sub(r"[^0-9.\-]", "", str(x)) or default)
    except Exception:
        return default


def body_json(page):
    raw = page.body.decode("utf-8", "ignore") if page.body else page.html
    raw = raw[raw.find("{"):raw.rfind("}") + 1]
    return json.loads(raw)


def safe(name, n=70):
    s = re.sub(r"[^A-Za-z0-9]+", "_", (name or "").upper()).strip("_")
    return s[:n] or "UNKNOWN"


def atomic_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def write_text(path, text):
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


# ----------------------------------------------------------------- page cache (resume)
class PageStore:
    """Search-page results saved per URL so a stop/Resume never re-pulls a finished page."""

    def __init__(self, run_dir, name):
        self.p = os.path.join(run_dir, "search_%s.json" % name)
        self.d = {}
        if os.path.exists(self.p):
            try:
                self.d = json.load(open(self.p, encoding="utf-8"))
            except Exception:
                os.replace(self.p, self.p + ".corrupt")

    def get(self, u):
        return self.d.get(u)

    def put(self, u, v):
        self.d[u] = v
        atomic_json(self.p, self.d)


class ZillowGate:
    """Zillow through the shared Scrapling layer: tier 1 (Scrapling Fetcher) paced; on a block, one
    StealthyFetcher try (Scrapling tier 2); if that also fails, cool down and report a wall."""

    def __init__(self, job, Fetch):
        self.job = job
        self.t1 = Fetch(job, tries=2, min_gap=3.0)
        self.Fetch = Fetch
        self.st = None
        self.stealth_ok = None
        self.blocks = 0

    def get(self, url):
        try:
            pg = self.t1.get(url, allow_escalate=False)
            self.blocks = 0
            return pg
        except Exception as e:
            if "Blocked" not in type(e).__name__:
                raise
            first = e
        if self.stealth_ok is not False:
            try:
                if self.st is None:
                    self.st = self.Fetch(self.job, tries=1, min_gap=3.0)
                    self.st.tier = 2
                pg = self.st.get(url, allow_escalate=False)
                self.stealth_ok = True
                self.blocks = 0
                return pg
            except Exception as e2:
                self.stealth_ok = False
                self.job.log("  Zillow StealthyFetcher also refused (%s)" % str(e2)[:70])
        self.blocks += 1
        self.job.log("  Zillow refused a page - cooling 90s (%d in a row)" % self.blocks)
        time.sleep(90)
        raise first

    def close(self):
        for f in (self.t1, self.st):
            try:
                if f is not None:
                    f.close()
            except Exception:
                pass


# ----------------------------------------------------------------- sources
def zillow_search(job, fx, county, store):
    """All Zillow land listings for the county, price-sliced so no slice passes Zillow's 800 cap."""
    slug = "https://www.zillow.com/%s-county-fl/land/" % county.lower().replace(" ", "-")
    meta = store.get("_region")
    if not meta:
        pg = fx.get(slug)
        m = re.search(r'"regionSelection":\[\{"regionId":(\d+),"regionType":(\d+)\}\]', pg.html)
        if not m:
            raise Stop("Zillow page has no region id (layout changed or bot wall)")
        meta = {"regionId": int(m.group(1)), "regionType": int(m.group(2))}
        store.put("_region", meta)

    def url(page, lo, hi):
        fs = dict(ZFS)
        fs["price"] = {"min": lo, "max": hi}
        q = {"pagination": {"currentPage": page}, "isMapVisible": False, "isListVisible": True,
             "regionSelection": [meta], "filterState": fs}
        return slug + "?searchQueryState=" + urllib.parse.quote(json.dumps(q, separators=(",", ":")))

    out, failed = {}, 0
    slices = [(ZCUTS[i], ZCUTS[i + 1] - 1) for i in range(len(ZCUTS) - 1)]
    while slices:
        lo, hi = slices.pop(0)
        page, total = 1, None
        while True:
            u = url(page, lo, hi)
            got = store.get(u)
            if got is None:
                try:
                    pg = fx.get(u)
                    d = next_data(pg.html) or {}
                    sr = find(d, "listResults") or {}
                    t = find(d, "totalResultCount") or {}
                    got = {"total": t.get("totalResultCount", 0), "rows": [zrow(r) for r in sr.get("listResults") or []],
                           "next": bool(re.search(r'"nextUrl":"[^"]+"', pg.html))}
                    if not d:
                        raise ValueError("no __NEXT_DATA__ on the Zillow page")
                    store.put(u, got)
                except Exception as e:
                    if "Blocked" in type(e).__name__ or isinstance(e, Stop):
                        raise Stop("Zillow bot wall (%s)" % str(e)[:80])
                    failed += 1
                    job.record_error("ZILLOW %s $%d-%d p%d" % (county, lo, hi, page), "zillow_search", e)
                    break
            total = got["total"]
            if page == 1 and total > ZMAX and hi - lo > 2000:
                mid = (lo + hi) // 2
                slices[:0] = [(lo, mid), (mid + 1, hi)]
                break
            for r in got["rows"]:
                out[r["zpid"]] = r
            job.progress(len(out), max(len(out), total), "%s Zillow $%s-%s page %d" % (county, lo, hi, page))
            if not got["rows"] or not got["next"] or page * 41 >= min(total, ZMAX):
                break
            page += 1
    return list(out.values()), failed


def zrow(r):
    hi = ((r.get("hdpData") or {}).get("homeInfo") or {})
    unit = (hi.get("lotAreaUnit") or "").lower()
    lot = num(hi.get("lotAreaValue"))
    acres = lot if unit.startswith("acre") else (lot / 43560 if lot else 0)
    url = r.get("detailUrl") or ""
    if url.startswith("/"):
        url = "https://www.zillow.com" + url
    return {"src": "Zillow", "zpid": str(r.get("zpid") or hi.get("zpid") or ""), "url": url,
            "address": r.get("addressStreet") or hi.get("streetAddress") or "", "city": r.get("addressCity") or hi.get("city") or "",
            "zip": str(r.get("addressZipcode") or hi.get("zipcode") or ""), "price": num(r.get("unformattedPrice") or hi.get("price")),
            "acres": round(acres, 3), "dom": hi.get("daysOnZillow"), "price_change": num(hi.get("priceChange")),
            "price_change_date": (datetime.datetime.fromtimestamp(hi["datePriceChanged"] / 1000, datetime.timezone.utc).date().isoformat()
                                  if hi.get("datePriceChanged") else ""),
            "price_reduction": hi.get("priceReduction") or r.get("flexFieldText") or "", "status": hi.get("homeStatus") or r.get("statusType") or "",
            "brokerage": r.get("brokerName") or "", "tax_assessed": hi.get("taxAssessedValue") or "",
            "lat": (r.get("latLong") or {}).get("latitude") or hi.get("latitude"),
            "lon": (r.get("latLong") or {}).get("longitude") or hi.get("longitude"), "home_type": hi.get("homeType") or ""}


def landwatch_search(job, fx, county, store):
    base = "https://www.landwatch.com/florida-land-for-sale/%s-county" % county.lower().replace(" ", "-")
    out, failed = {}, 0
    for band in ("/acres-under-1", "/acres-1-5", "/acres-5-20", "/acres-over-20"):
        page = 1
        while True:
            u = base + band + ("" if page == 1 else "/page-%d" % page)
            got = store.get(u)
            if got is None:
                try:
                    pg = fx.get(u)
                    d = lw_json(pg.html, "propertyResults")
                    if d is None:
                        raise ValueError("no propertyResults on the LandWatch page")
                    got = {"total": d.get("totalCount") or 0, "next": bool((d.get("paginationData") or {}).get("nextLink")),
                           "rows": [lwrow(r) for r in d.get("propertyResults") or []
                                    if (r.get("county") or "").lower().startswith(county.lower())]}
                    store.put(u, got)
                except Exception as e:
                    if "Blocked" in type(e).__name__:
                        raise Stop("LandWatch bot wall (%s)" % str(e)[:80])
                    failed += 1
                    job.record_error("LANDWATCH %s %s p%d" % (county, band, page), "landwatch_search", e)
                    break
            for r in got["rows"]:
                out[r["lwid"]] = r
            job.progress(len(out), max(len(out), got["total"]), "%s LandWatch %s page %d" % (county, band, page))
            if not got["next"]:
                break
            page += 1
    return list(out.values()), failed


def lwrow(r):
    url = r.get("canonicalUrl") or ""
    full = url if url.startswith("http") else "https://www.landwatch.com" + url
    return {"src": "LandWatch", "lwid": str(r.get("siteListingId") or url.rsplit("/", 1)[-1]), "url": full,
            "address": r.get("address") or "", "city": r.get("city") or "", "zip": str(r.get("zip") or ""),
            "price": num(r.get("price")), "acres": num(r.get("acres")), "price_change": num(r.get("priceChangeAmount")),
            "agent": r.get("brokerName") or "", "brokerage": r.get("brokerCompany") or "", "agent_phone": r.get("brokerPhone") or "",
            "lat": r.get("latitude"), "lon": r.get("longitude"), "status": "active"}


def try_blocked_source(job, Fetch, name, url):
    """Realtor.com / Redfin: one search page through every Scrapling tier; never fatal."""
    try:
        fx = Fetch(job, tries=2)
        try:
            pg = fx.get(url)
        finally:
            fx.close()
        job.log("  %s answered (HTTP %s via %s) - parser not enabled yet, rows come from Zillow/LandWatch/import"
                % (name, pg.status, pg.tier))
        return "answered"
    except Exception as e:
        job.log("  %s refused this PC (%s) - skipped this run, no captcha solving" % (name, str(e)[:90]))
        return "blocked"


# ----------------------------------------------------------------- enrichment
def owner_lookup(fx, lat, lon):
    if not lat or not lon:
        return {}
    q = {"geometry": "%s,%s" % (lon, lat), "geometryType": "esriGeometryPoint", "inSR": "4326",
         "spatialRel": "esriSpatialRelIntersects", "outFields": OWN_FIELDS, "returnGeometry": "false", "f": "json"}
    d = body_json(fx.get(CADASTRAL + "?" + urllib.parse.urlencode(q)))
    f = d.get("features") or []
    return (f[0].get("attributes") or {}) if f else {}


def flood_lookup(fx, lat, lon):
    if not lat or not lon:
        return {}
    q = {"geometry": "%s,%s" % (lon, lat), "geometryType": "esriGeometryPoint", "inSR": "4326",
         "spatialRel": "esriSpatialRelIntersects", "outFields": "FLD_ZONE,ZONE_SUBTY,SFHA_TF", "returnGeometry": "false", "f": "json"}
    d = body_json(fx.get(FEMA + "?" + urllib.parse.urlencode(q)))
    return {"zones": sorted({(x.get("attributes") or {}).get("FLD_ZONE") or "" for x in d.get("features") or []} - {""}),
            "raw": d.get("features") or []}


def zillow_detail(html):
    out = {}
    m = re.search(r'\\?"attributionInfo\\?":\{(.*?)\}', html or "")
    blob = (m.group(1) if m else "").replace('\\"', '"')
    for k, key in (("agent", "agentName"), ("agent_phone", "agentPhoneNumber"), ("agent_email", "agentEmail"),
                   ("brokerage", "brokerName"), ("broker_phone", "brokerPhoneNumber"), ("mls_id", "mlsId"), ("mls_name", "mlsName")):
        mm = re.search(r'"%s":"([^"]*)"' % key, blob)
        out[k] = mm.group(1) if mm else ""
    mm = re.search(r'\\?"daysOnZillow\\?":(\d+)', html or "")
    if mm:
        out["dom"] = int(mm.group(1))
    mm = re.search(r'\\?"datePosted\\?":(\d{12,13})', html or "")
    if mm:
        out["listing_date"] = datetime.datetime.fromtimestamp(int(mm.group(1)) / 1000, datetime.timezone.utc).date().isoformat()
    return out


def lw_detail(html):
    out = {}
    m = re.search(r'"listingDate":"([0-9-]+)', html or "")
    out["listing_date"] = m.group(1) if m else ""
    pn = re.search(r'"phoneNumbers":\{[^}]*\}', html or "")
    if pn:
        try:
            ph = json.loads(pn.group(0)[len('"phoneNumbers":'):])
            out["agent_phone"] = ph.get("cellPhone") or ph.get("officePhone") or ph.get("listingPhone") or ""
        except Exception:
            pass
    m = re.search(r'"mlsId":"?([^",}]*)', html or "")
    out["mls_id"] = m.group(1) if m and m.group(1) != "null" else ""
    m = re.search(r'"email":"([^"@]+@[^"]+)"', html or "")
    out["agent_email"] = m.group(1) if m else ""
    return out


def score(r):
    s = min(r.get("days_on_market") or 0, 1095) / 1095 * 40
    cut = r.get("price_cut_pct") or 0
    s += (min(abs(cut), 0.4) / 0.4 * 20) if cut < 0 else 0
    s += 8 * min(r.get("price_cuts") or 0, 3) / 3
    fl = r.get("flags", "")
    s += (12 if "ESTATE_HEIRS" in fl else 0) + (6 if "TRUST" in fl else 0) + (10 if "OUT_OF_STATE_OWNER" in fl else 0)
    s += 6 if "EXPIRED_OR_RELISTED" in fl else 0
    ratio = r.get("list_to_just_value")
    if isinstance(ratio, (int, float)) and ratio > 2:
        s += 4
    return round(s, 1)


# ----------------------------------------------------------------- main
def check_packages():
    miss = []
    for mod, pipname in (("scrapling.fetchers", "scrapling[fetchers]"), ("openpyxl", "openpyxl"), ("curl_cffi", "curl_cffi")):
        try:
            __import__(mod)
        except Exception:
            miss.append(pipname)
    return miss


def main(job):
    miss = check_packages()
    if miss:
        job.log("MISSING PACKAGE(S): %s. Fix: close this window and double-click READYLAND COMMAND CENTER.bat "
                "(it installs them), or run:  python -m pip install %s" % (", ".join(miss), " ".join(miss)))
        return job.finish(1, "missing package(s): " + ", ".join(miss))
    from core.fetch import Fetch

    inp = job.inputs
    counties = inp.get("counties") or ["Lee", "Lake"]
    if isinstance(counties, str):
        counties = [c.strip() for c in counties.split(",") if c.strip()]
    bad = [c for c in counties if c not in FL_COUNTIES]
    try:
        min_dom = int(inp.get("min_dom") if inp.get("min_dom") not in (None, "") else 150)
        min_ac = float(inp.get("min_acres") or 0)
        cap = int(inp.get("max_listings") or job.d.get("limit") or 0)
        if min_dom < 0 or min_ac < 0 or cap < 0:
            raise ValueError("negative number")
    except Exception as e:
        bad.append("numbers (%s)" % e)
    if job.mode == "import" and not os.path.isfile(str(inp.get("csv_path") or "")):
        bad.append("csv_path not found: %s" % inp.get("csv_path"))
    if bad or not counties:
        job.log("BAD INPUT: %s" % (", ".join(bad) or "no county picked"))
        return job.finish(8, "bad input: " + (", ".join(bad) or "no county picked"))

    leads_root = job.d.get("leads_root") or os.path.join(job.d.get("readyland_root", HERE), "LEADS")
    label = job.d.get("run_label") or time.strftime("RUN_%Y%m%d")
    fx = job.fetcher()
    zfx = ZillowGate(job, Fetch)        # Zillow has its own pacing + tier state
    totals = {"stale": 0, "errors": 0, "partial": False, "blocked": [], "xlsx": []}
    try:
        if job.mode != "import":
            job.log("== Realtor.com / Redfin check (Scrapling all tiers, no captcha solving)")
            for name, u in (("Realtor.com", "https://www.realtor.com/realestateandhomes-search/%s-County_FL/type-land" % counties[0].replace(" ", "-")),
                            ("Redfin", "https://www.redfin.com/county/464/FL/Lee-County/filter/property-type=land")):
                if job.checkpoint.get("_probe_" + name).get("v") is None:
                    cache = os.path.join(job.d.get("readyland_root") or HERE, "cache", "listings_stale")
                    os.makedirs(cache, exist_ok=True)
                    cp = os.path.join(cache, "probe_%s.json" % safe(name))
                    try:
                        prev = json.load(open(cp, encoding="utf-8"))
                    except Exception:
                        prev = {}
                    if prev.get("v") == "blocked" and time.time() - prev.get("t", 0) < 12 * 3600:
                        v = "blocked"
                        job.log("  %s refused this PC %.0f min ago - not retried for 12 h" % (name, (time.time() - prev["t"]) / 60))
                    else:
                        v = try_blocked_source(job, Fetch, name, u)
                        atomic_json(cp, {"v": v, "t": time.time()})
                    job.checkpoint.set("_probe_" + name, v=v, complete=True)
                if job.checkpoint.get("_probe_" + name).get("v") == "blocked":
                    totals["blocked"].append(name)
        for county in counties:
            run_county(job, fx, zfx, county, min_dom, min_ac, cap, leads_root, label, totals)
    finally:
        for f in (fx, zfx):
            try:
                f.close()
            except Exception:
                pass

    msg = "%d stale land listings in %s" % (totals["stale"], ", ".join(counties))
    if totals["blocked"]:
        msg += "; skipped (bot wall): %s" % ", ".join(totals["blocked"])
    if totals["xlsx"]:
        msg += "; sheet: %s" % " | ".join(totals["xlsx"])
    if totals.get("all_blocked"):
        job.log("Every listing site refused this PC right now. Wait 30-60 minutes, then RESUME.")
        return job.finish(2, msg + " - listing sites refused this PC; wait 30-60 min and RESUME")
    if totals.get("zillow_wall"):
        job.log("Zillow put up a bot wall part-way. Wait 30-60 minutes, then RESUME - finished listings are kept.")
        return job.finish(2, msg + " - Zillow bot wall; wait 30-60 min and RESUME")
    if totals["partial"] or job.errors.n:
        job.log("Some pages/records failed (see errors.csv). RESUME finishes only those.")
        return job.finish(4, msg + " - %d record(s) failed, RESUME to finish" % job.errors.n)
    if totals["stale"] == 0:
        job.log("0 matching stale listings for these filters.")
    return job.finish(0, msg)


def run_county(job, fx, zfx, county, min_dom, min_ac, cap, leads_root, label, totals):
    job.log("== %s County" % county)
    cands, ok_sources = [], 0
    if job.mode == "import":
        rows = list(csv.DictReader(open(job.inputs["csv_path"], encoding="utf-8-sig")))
        for r in rows:
            cands.append({"src": "Import", "url": r.get("url", ""), "address": r.get("address", ""), "zip": r.get("zip", ""),
                          "city": "", "price": num(r.get("price")), "acres": num(r.get("acres")), "dom": int(num(r.get("days_on_market"))),
                          "price_cuts": int(num(r.get("price_cuts"))), "status": r.get("status", ""), "agent": r.get("agent", ""),
                          "brokerage": r.get("brokerage", ""), "agent_phone": r.get("agent_phone", ""), "agent_email": r.get("agent_email", ""),
                          "price_history": r.get("price_history", ""), "lat": r.get("lat"), "lon": r.get("lon"),
                          "rid": "IMP" + re.sub(r"[^A-Za-z0-9]", "", r.get("url", ""))[-24:]})
        ok_sources = 1
        job.log("  %d rows read from %s" % (len(cands), job.inputs["csv_path"]))
    else:
        zrows, lrows = [], []
        try:
            zrows, f = zillow_search(job, zfx, county, PageStore(job.run_dir, "zillow_" + county))
            ok_sources += 1
            totals["partial"] |= bool(f)
            job.log("  Zillow: %d land listings" % len(zrows))
        except Exception as e:
            totals["blocked"].append("Zillow " + county)
            totals["partial"] = True
            job.log("  Zillow skipped: %s" % str(e)[:120])
        try:
            lrows, f = landwatch_search(job, fx, county, PageStore(job.run_dir, "landwatch_" + county))
            ok_sources += 1
            totals["partial"] |= bool(f)
            job.log("  LandWatch: %d land listings" % len(lrows))
        except Exception as e:
            totals["blocked"].append("LandWatch " + county)
            totals["partial"] = True
            job.log("  LandWatch skipped: %s" % str(e)[:120])
        if ok_sources == 0:
            totals["all_blocked"] = True
            return
        zkey = {}
        for r in zrows:
            r["rid"] = "Z" + r["zpid"]
            zkey[norm_addr(r["address"]) + "|" + r["zip"][:5]] = r
            cands.append(r)
        for r in lrows:
            k = norm_addr(r["address"]) + "|" + r["zip"][:5]
            if r["address"] and k in zkey:           # same lot on both sites: keep Zillow row, add LandWatch link
                z = zkey[k]
                z["lw_url"] = r["url"]
                z.setdefault("lw_price_change", r["price_change"])
                if not z.get("agent_phone"):
                    z["agent_phone"] = r["agent_phone"]
                continue
            r["rid"] = "LW" + r["lwid"]
            cands.append(r)

    cands = [r for r in cands if (r.get("acres") or 0) >= min_ac and (r.get("price") or 0) > 0]

    # quick pre-filter with what the search pages already show (Zillow DOM, cuts); LandWatch-only rows
    # need their listing page for the listing date
    def maybe_stale(r):
        if r["src"] == "LandWatch":
            return True
        cuts = r.get("price_cuts") or (1 if (r.get("price_change") or 0) < 0 else 0)
        exp = any(w in (r.get("status") or "").lower() for w in EXPIRED_WORDS)
        return (r.get("dom") or 0) >= min_dom or cuts >= 2 or exp
    work = [r for r in cands if maybe_stale(r)]
    work.sort(key=lambda r: (r["src"] == "LandWatch", -(r.get("dom") or 0)))
    if cap:
        work = work[:cap]
    job.log("  %d listings to check (%d total after acreage filter)" % (len(work), len(cands)))

    rows_out = []
    zwall = [0, False]          # consecutive Zillow blocks, wall announced
    seen = getattr(job, "seen", None)
    for i, r in enumerate(work):
        key = "%s|%s" % (county, r["rid"])
        cp = job.checkpoint.get(key)
        if cp.get("complete"):
            if cp.get("row"):
                rows_out.append(cp["row"])
            job.progress(i + 1, len(work), "%s listings" % county)
            continue
        if r["src"] == "Zillow" and zfx.blocks >= 4:
            if not zwall[1]:
                job.log("  Zillow keeps refusing listing pages (bot wall) - the rest of the Zillow listings wait for RESUME")
                zwall[1] = True
                totals["zillow_wall"] = True
            job.record_error(r["rid"], "listing", RuntimeError("skipped - Zillow bot wall, RESUME later"))
            continue
        try:
            row = do_listing(job, fx, zfx, county, r, min_dom, leads_root, label, seen)
            job.checkpoint.set(key, complete=True, row=row, folder=(row or {}).get("folder", ""))
            if row:
                rows_out.append(row)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            job.record_error(r["rid"] + " " + r.get("address", ""), "listing", e)
        job.progress(i + 1, len(work), "%s listings (%d stale)" % (county, len(rows_out)))
    totals["stale"] += len(rows_out)
    if rows_out:
        p = write_xlsx(job, county, rows_out, leads_root)
        if p:
            totals["xlsx"].append(p)
    else:
        job.log("  0 matching stale listings in %s" % county)


def do_listing(job, fx, zfx, county, r, min_dom, leads_root, label, seen):
    docs, missing = [], []
    det, page_html, lw_html = {}, "", ""
    if r["src"] == "Zillow":
        pg = zfx.get(r["url"])
        page_html = pg.html
        det = zillow_detail(page_html)
        if r.get("lw_url"):
            try:
                lw_html = fx.get(r["lw_url"]).html
                for k, v in lw_detail(lw_html).items():
                    if v and not det.get(k):
                        det[k] = v
            except Exception as e:
                missing.append("LandWatch page: %s" % str(e)[:60])
    elif r["src"] == "LandWatch":
        pg = fx.get(r["url"])
        lw_html = pg.html
        det = lw_detail(lw_html)
    dom = det.get("dom") if det.get("dom") is not None else r.get("dom")
    ld = det.get("listing_date") or ""
    if dom is None and ld:
        try:
            dom = (TODAY - datetime.date.fromisoformat(ld[:10])).days
        except Exception:
            dom = None
    dom = int(dom or 0)
    chg = r.get("price_change") or 0
    cuts = int(r.get("price_cuts") or (1 if chg < 0 else 0))
    expired = any(w in (r.get("status") or "").lower() for w in EXPIRED_WORDS)
    if not (dom >= min_dom or cuts >= 2 or expired):
        return None                                  # checked, not stale: no folder, no row

    own, fl = {}, {}
    try:
        own = owner_lookup(fx, r.get("lat"), r.get("lon"))
    except Exception as e:
        missing.append("owner record: %s" % str(e)[:60])
    try:
        fl = flood_lookup(fx, r.get("lat"), r.get("lon"))
    except Exception as e:
        missing.append("flood record: %s" % str(e)[:60])

    owner = (own.get("OWN_NAME") or "").strip()
    ost = (own.get("OWN_STATE") or "").strip().upper()
    flags = ["LAND"]
    if ESTATE.search(owner.upper()):
        flags.append("ESTATE_HEIRS")
    if TRUST.search(owner.upper()):
        flags.append("TRUST")
    if ost and ost not in ("FL", "FLORIDA"):
        flags.append("OUT_OF_STATE_OWNER")
    if expired:
        flags.append("EXPIRED_OR_RELISTED")
    flags.append("2PLUS_PRICE_CUTS" if cuts >= 2 else ("PRICE_CUT" if cuts == 1 else ""))
    if dom >= 365:
        flags.append("LISTED_1YR_PLUS")
    if not own:
        flags.append("OWNER_NOT_MATCHED")
    flags = [f for f in flags if f]
    price = r.get("price") or 0
    jv = num(own.get("JV"))
    mail = ", ".join(str(x).strip() for x in (own.get("OWN_ADDR1"), own.get("OWN_ADDR2"), own.get("OWN_CITY"), ost,
                                                str(own.get("OWN_ZIPCD") or "").split(".")[0]) if x and str(x).strip())
    row = {"county": county, "source": r["src"] + (" + LandWatch" if r.get("lw_url") else ""), "record": r["rid"],
           "url": r["url"], "landwatch_url": r.get("lw_url", "") if r["src"] == "Zillow" else "",
           "address": ", ".join(x for x in (r.get("address"), r.get("city"), r.get("zip")) if x),
           "acres": r.get("acres") or "", "list_price": price, "opening_offer_50pct": round(price * 0.5),
           "days_on_market": dom, "listing_date": ld, "price_cuts": cuts, "last_price_change": chg,
           "price_cut_pct": round(chg / (price - chg), 3) if chg and price - chg else 0,
           "price_history": r.get("price_history") or ("%s on %s" % (r.get("price_reduction") or chg, r.get("price_change_date") or "?") if chg else ""),
           "status": r.get("status") or "active", "agent": det.get("agent") or r.get("agent") or "",
           "brokerage": det.get("brokerage") or r.get("brokerage") or "",
           "agent_phone": det.get("agent_phone") or r.get("agent_phone") or det.get("broker_phone") or "",
           "agent_email": det.get("agent_email") or r.get("agent_email") or "", "mls_id": det.get("mls_id", ""),
           "owner": owner, "owner_mailing": mail, "parcel_id": own.get("PARCEL_ID", ""), "just_value": jv or "",
           "list_to_just_value": round(price / jv, 2) if jv else "", "roll_acres": round(num(own.get("LND_SQFOOT")) / 43560, 3) if own.get("LND_SQFOOT") else "",
           "dor_use_code": own.get("DOR_UC", ""), "flood_zone": ";".join(fl.get("zones") or []) or ("none mapped" if fl else ""),
           "flags": "; ".join(flags)}
    row["motivation_score"] = score(row)

    # ---- lead folder + documents
    prev = seen.get(county, r["rid"]) if seen else None
    base = os.path.join(leads_root, county.upper(), "LISTINGS_STALE", label)
    folder = prev["folder"] if prev else os.path.join(base, "%s__%s" % (safe(owner or row["address"]), safe(r["rid"], 40)))
    os.makedirs(folder, exist_ok=True)
    n = 1
    if page_html:
        write_text(os.path.join(folder, "%s__%02d_LISTING_PAGE_%s.html" % (r["rid"], n, r["src"].upper())), page_html); n += 1
    if lw_html:
        write_text(os.path.join(folder, "%s__%02d_LISTING_PAGE_LANDWATCH.html" % (r["rid"], n)), lw_html); n += 1
    if r["src"] == "Import":
        write_text(os.path.join(folder, "%s__%02d_IMPORT_ROW.json" % (r["rid"], n)), json.dumps(r, indent=1)); n += 1
    if own:
        write_text(os.path.join(folder, "%s__%02d_OWNER_RECORD_FL_DOR_CADASTRAL.json" % (r["rid"], n)),
                   json.dumps({"source": CADASTRAL, "lat": r.get("lat"), "lon": r.get("lon"), "record": own}, indent=1)); n += 1
    if fl:
        write_text(os.path.join(folder, "%s__%02d_FLOOD_ZONE_FEMA_NFHL.json" % (r["rid"], n)),
                   json.dumps({"source": FEMA, "lat": r.get("lat"), "lon": r.get("lon"), "zones": fl.get("zones"), "features": fl.get("raw")}, indent=1)); n += 1
    if not page_html and not lw_html and r["src"] != "Import":
        missing.append("listing page")
    if missing:
        write_text(os.path.join(folder, "missing_docs.txt"), "\n".join(missing))
        job.log("  %s: missing %s" % (r["rid"], "; ".join(missing)))
    row["folder"] = folder
    job.emit_lead({"county": county, "state": "FL", "source": "LISTINGS_STALE", "record_number": r["rid"],
                   "record_type": "Stale land listing", "subject_name": owner or row["address"],
                   "petitioner_name": row["agent"], "petitioner_address": row["brokerage"], "attorney": row["brokerage"],
                   "attorney_phone": row["agent_phone"], "property": "; ".join(x for x in (row["parcel_id"], row["address"]) if x),
                   "phones": row["agent_phone"], "emails": row["agent_email"], "amount": str(int(price)), "flags": row["flags"],
                   "status": row["status"], "folder_path": folder, "docs": str(n - 1), "url": r["url"], "engine": "listings_stale",
                   "missing_docs": "; ".join(missing),
                   "extra": json.dumps({k: row[k] for k in ("days_on_market", "price_cuts", "motivation_score", "opening_offer_50pct",
                                                           "flood_zone", "list_to_just_value", "owner_mailing", "acres")})})
    if seen:
        seen.mark(county, r["rid"], folder, complete=not missing)
    if missing:
        raise RuntimeError("documents missing: " + "; ".join(missing))   # logged; Resume retries this record
    return row


COLS = ["motivation_score", "county", "address", "acres", "list_price", "opening_offer_50pct", "days_on_market", "listing_date",
        "price_cuts", "last_price_change", "price_cut_pct", "price_history", "status", "agent", "brokerage", "agent_phone",
        "agent_email", "mls_id", "owner", "owner_mailing", "parcel_id", "just_value", "list_to_just_value", "roll_acres",
        "dor_use_code", "flood_zone", "flags", "url", "landwatch_url", "source", "folder"]


def write_xlsx(job, county, rows, leads_root):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    rows = sorted(rows, key=lambda r: -(r.get("motivation_score") or 0))
    wb = Workbook()
    ws = wb.active
    ws.title = "Listings"
    ws.append(COLS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
    for r in rows:
        ws.append([r.get(c, "") for c in COLS])
        for col in ("url", "landwatch_url", "folder"):
            v = r.get(col)
            if v:
                ws.cell(ws.max_row, COLS.index(col) + 1).hyperlink = v
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ag = wb.create_sheet("Agents")
    ag.append(["agent", "brokerage", "agent_phone", "agent_email", "stale_listings", "total_list_price", "max_motivation", "addresses", "urls"])
    for c in ag[1]:
        c.font = Font(bold=True)
    groups = {}
    for r in rows:
        groups.setdefault((r.get("agent") or "(no agent listed)", r.get("brokerage") or ""), []).append(r)
    for (a, b), g in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        phone = next((x["agent_phone"] for x in g if x.get("agent_phone")), "")
        email = next((x["agent_email"] for x in g if x.get("agent_email")), "")
        ag.append([a, b, phone, email, len(g), sum(x.get("list_price") or 0 for x in g), max(x.get("motivation_score") or 0 for x in g),
                   " | ".join(x["address"] for x in g)[:3000], " | ".join(x["url"] for x in g)[:3000]])
    ag.freeze_panes = "A2"
    d = os.path.join(leads_root, county.upper(), "LISTINGS_STALE")
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, "LISTINGS_STALE_%s.xlsx" % county.upper())
    tmp = os.path.join(d, "~tmp_LISTINGS_STALE_%s_%d.xlsx" % (county.upper(), os.getpid()))
    wb.save(tmp)
    try:
        os.replace(tmp, out)
    except PermissionError:
        out = os.path.join(d, "LISTINGS_STALE_%s_%s.xlsx" % (county.upper(), time.strftime("%Y%m%d_%H%M%S")))
        os.replace(tmp, out)
        job.log("  LISTINGS_STALE_%s.xlsx is open in Excel - saved a copy instead: %s" % (county.upper(), out))
    job.log("  saved %s (%d listings, %d agents)" % (out, len(rows), len(groups)))
    return out


if __name__ == "__main__":
    sys.path.insert(0, os.environ.get("READYLAND_ROOT") or os.path.abspath(os.path.join(HERE, "..", "..")))
    try:
        from core.job import Job
    except Exception as e:  # core missing/broken: one plain line, never a raw traceback
        print("READYLAND core could not load (%s: %s). Re-copy the READYLAND\\core folder, then RESUME." % (type(e).__name__, e))
        sys.exit(1)
    sys.exit(Job.from_argv().run(main))
