"""READYLAND engine: Zillow LAND listings + sold comps (any county).

Built from the user's own solved method (zillow_recon on his server, backed up on D:):
the public async-create-search-page-state endpoint, driven with a real Chrome TLS
fingerprint (curl_cffi impersonation) - here through the shared Scrapling fetch layer
(core.fetch.Fetch -> Scrapling FetcherSession).  When that is blocked it falls back to his
second method: a Scrapling StealthyFetcher (Camoufox) page and an in-page fetch() call.
Read-only: search + view only.  No logins, no credentials.

Modes
  listings : for-sale vacant land. Tiles the county (beats Zillow's ~820 results cap),
             flags STALE (days on Zillow), PRICE CUT, FSBO, motivated-seller words,
             opens listing pages for agent name + phone + MLS#, one folder per
             motivated listing (listing JSON + detail JSON), rows into MASTER_LEADS.
             Also writes ZILLOW_LAND_<COUNTY>.csv in the listings_stale "import" format.
  sold     : sold land comps -> price, acres, $/acre, medians by acreage band and zip.
"""
import csv, datetime, json, os, re, statistics, sys, time, random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("READYLAND_ROOT") or os.path.dirname(os.path.dirname(HERE)))
from core.job import Job, safe, safe_num                       # noqa: E402
from core.safety import (EngineError, Blocked, GeoBlocked, SiteChanged, atomic_json,   # noqa: E402
                         backoff)

URL = "https://www.zillow.com/async-create-search-page-state"
HDR = {"content-type": "application/json", "accept": "*/*", "origin": "https://www.zillow.com",
       "referer": "https://www.zillow.com/homes/", "accept-language": "en-US,en;q=0.9"}
AUTOC = "https://www.zillowstatic.com/autocomplete/v3/suggestions"
GAZ = os.path.join(HERE, "2023_Gaz_counties_national.txt")
CAP = 800                      # Zillow returns ~820 max per query -> split tiles above this
MAX_DEPTH = 5
KEYWORDS = {"ESTATE": "ESTATE", "HEIRS": "HEIRS", "PROBATE": "PROBATE", "MOTIVATED": "MOTIVATED",
            "MUST SELL": "MUST_SELL", "AS-IS": "AS_IS", "AS IS": "AS_IS", "BANK OWNED": "BANK_OWNED",
            "REDUCED": "REDUCED", "TAX DEED": "TAX_DEED", "DIVORCE": "DIVORCE", "OWNER FINANC": "OWNER_FINANCE",
            "SELLER FINANC": "OWNER_FINANCE", "LANDLOCKED": "LANDLOCKED", "NO ACCESS": "NO_ACCESS",
            "WETLAND": "WETLANDS", "BELOW APPRAISED": "BELOW_APPRAISAL", "MAKE AN OFFER": "MAKE_OFFER"}

TEST = os.environ.get("RL_TEST", "")        # test hooks: block | drop | badrecord:<zpid> | slow


class NetDown(EngineError):
    code = 4
    advice = "The internet connection dropped. Check it, then pick RESUME - finished work is kept."


class NoTileData(EngineError):
    code = 3
    advice = "Zillow answered with something that is not search data. RESUME in a few minutes."


# ------------------------------------------------------------------ county table
def load_counties():
    out = {}
    with open(GAZ, encoding="latin-1") as f:
        for i, line in enumerate(f):
            if i == 0:
                continue
            p = line.rstrip("\r\n").split("\t")
            if len(p) < 10:
                continue
            out.setdefault(p[0], []).append({"name": p[3].strip(), "fips": p[1], "sqmi": float(p[6]),
                                             "lat": float(p[8]), "lng": float(p[9])})
    return out


def find_county(table, st, name):
    key = re.sub(r"[^a-z ]", "", name.lower()).strip()
    key = re.sub(r"\s+(county|parish|borough)$", "", key)
    for c in table.get(st, []):
        n = re.sub(r"\s+(county|parish|borough|census area|municipality|city and borough)$", "", c["name"].lower())
        if re.sub(r"[^a-z ]", "", n).strip() == key:
            return c
    return None


def bbox(lat, lng, sqmi):
    import math
    side = math.sqrt(max(sqmi, 1.0))
    hl = max(0.20, min((side / 69.0) / 2 * 2.2, 1.30))
    hg = hl / max(math.cos(math.radians(lat)), 0.3)
    return {"north": lat + hl, "south": lat - hl, "east": lng + hg, "west": lng - hg}


# ------------------------------------------------------------------ zillow access (Scrapling)
class Z:
    def __init__(self, job):
        self.job = job
        self.fx = job.fetcher(min_gap=float(os.environ.get("RL_GAP", "5.0")), tries=2)
        self.calls = 0
        self.stealth_ok = None

    def close(self):
        try:
            self.fx.close()
        except Exception:
            pass

    def _pause(self):
        self.calls += 1
        time.sleep(random.random() * float(os.environ.get("RL_JITTER", "2.5")))
        if self.calls % 30 == 0:
            w = float(os.environ.get("RL_PAUSE", "25")) + random.random() * 10
            self.job.log("  short pause (%ds) so Zillow does not flag the run" % w)
            time.sleep(w)

    def _stealth_search(self, payload):
        """His second method: Camoufox page + in-page fetch (passes PerimeterX)."""
        JS = ('async (p)=>{const r=await fetch("%s",{method:"PUT",headers:{"content-type":"application/json"},'
              'body:JSON.stringify(p),credentials:"include"});return {status:r.status, body: await r.text()};}' % URL)
        box = {}

        def act(page):
            try:
                box["res"] = page.evaluate(JS, payload)
            except Exception as e:
                box["err"] = str(e)[:100]
            return page
        self.fx.stealth().fetch("https://www.zillow.com/homes/", page_action=act)
        res = box.get("res") or {}
        if res.get("status") == 200:
            return json.loads(res["body"])
        raise Blocked("Zillow stealth browser answered HTTP %s" % res.get("status", box.get("err", "?")))

    def search(self, payload):
        job = self.job
        if TEST == "block":
            raise Blocked("TEST: simulated bot wall")
        if TEST == "drop":
            raise NetDown("TEST: simulated network drop")
        last = None
        for attempt in range(1, 4):
            self._pause()
            try:
                page = self.fx.get(URL, method="put", json=payload, headers=HDR)
                body = (page.body or (page.html or "").encode("utf-8", "ignore")).strip()
                if not body.startswith(b"{"):
                    raise Blocked("Zillow answered with a page instead of data")
                return json.loads(body)
            except GeoBlocked:
                raise
            except (Blocked, ValueError) as e:
                last = e
                if "could not load" in str(e) and "HTTP" not in str(e):
                    last = NetDown(str(e))
                    time.sleep(backoff(attempt, base=6))
                    continue
                job.log("  Zillow blocked the fast method (%s) - trying the stealth browser" % str(e)[:60])
                try:
                    return self._stealth_search(payload)
                except Exception as e2:
                    last = Blocked("both methods blocked: %s" % str(e2)[:80])
                    if attempt >= 2:
                        break
                    w = float(os.environ.get("RL_COOL", "600"))
                    job.log("  Zillow cool-down: waiting %d min, then trying again (Ctrl+C stops; RESUME continues)" % (w // 60))
                    time.sleep(w)
            except Exception as e:
                last = NetDown("network problem: %s" % str(e)[:80])
                time.sleep(backoff(attempt, base=6))
        raise last if isinstance(last, EngineError) else Blocked(str(last))

    def region_id(self, county, st, cache):
        k = "%s|%s" % (st, county["fips"])
        if k in cache:
            return cache[k]
        q = "%s, %s" % (county["name"], st)
        page = self.fx.get(AUTOC + "?q=" + q.replace(" ", "%20"))
        data = json.loads(page.body or page.html or b"{}")
        for x in data.get("results", []):
            md = x.get("metaData", {})
            if md.get("regionType") == "county" and md.get("regionId"):
                if md.get("countyFIPS") in (None, county["fips"][-3:], county["fips"]):
                    cache[k] = int(md["regionId"])
                    return cache[k]
        return None


# ------------------------------------------------------------------ filters / rows
def fstate(mode, doz=None, min_ac=0, min_price=0, max_price=0):
    f = {"sort": {"value": "days"}, "land": {"value": True},
         "sf": {"value": False}, "con": {"value": False}, "tow": {"value": False}, "mf": {"value": False},
         "manu": {"value": False}, "apco": {"value": False}, "apa": {"value": False}}
    if mode == "listings":
        f.update({"fsba": {"value": True}, "fsbo": {"value": True}, "nc": {"value": True}, "cmsn": {"value": True},
                  "auc": {"value": True}, "fore": {"value": True}, "rs": {"value": False}})
    else:
        f.update({"fsba": {"value": False}, "fsbo": {"value": False}, "nc": {"value": False}, "cmsn": {"value": False},
                  "auc": {"value": False}, "fore": {"value": False}, "rs": {"value": True},
                  "doz": {"value": doz}})
    if min_ac:
        f["lot"] = {"min": int(min_ac * 43560)}
    if min_price or max_price:
        pr = {}
        if min_price:
            pr["min"] = int(min_price)
        if max_price:
            pr["max"] = int(max_price)
        f["price"] = pr
    return f


def payload_for(region, bb, mode, doz, page, flt=None):
    sqs = {"isMapVisible": True, "mapBounds": bb, "filterState": fstate(mode, doz, *(flt or (0, 0, 0))), "isListVisible": True,
           "mapZoom": 11, "regionSelection": [{"regionId": region, "regionType": 4}],
           "pagination": {"currentPage": page} if page > 1 else {}}
    return {"searchQueryState": sqs, "wants": {"cat1": ["total", "listResults"]}, "requestId": 2}


def acres_from(it, hi):
    v, u = hi.get("lotAreaValue"), (hi.get("lotAreaUnit") or "").lower()
    try:
        if v is not None:
            v = float(v)
            if u.startswith("acre") and v > 1000:      # Zillow sometimes labels sqft as acres (10,000 "acres")
                return round(v / 43560.0, 3)
            return round(v if u.startswith("acre") else v / 43560.0, 3)
    except (TypeError, ValueError):
        pass
    s = (it.get("lotAreaString") or "").lower().replace(",", "")
    m = re.search(r"([\d.]+)\s*(acre|sqft)", s)
    if m:
        try:
            x = float(m.group(1))
            return round(x if m.group(2) == "acre" else x / 43560.0, 3)
        except ValueError:
            pass
    return None


def money(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def norm_item(it, mode):
    hi = (it.get("hdpData") or {}).get("homeInfo") or {}
    z = str(it.get("zpid") or hi.get("zpid") or "")
    if not z:
        raise ValueError("listing without zpid")
    price = money(it.get("unformattedPrice")) or money(hi.get("price"))
    flex = " ".join(str(x) for x in (it.get("flexFieldText"), it.get("variableData") and it["variableData"].get("text")) if x)
    dom = hi.get("daysOnZillow")
    try:
        dom = int(dom) if dom is not None and int(dom) >= 0 else None
    except (TypeError, ValueError):
        dom = None
    cut = ""
    m = re.search(r"price cut[^\d$]*\$?([\d,]+)", flex, re.I)
    if m:
        cut = m.group(1).replace(",", "")
    elif hi.get("priceReduction"):
        cut = re.sub(r"[^\d]", "", str(hi.get("priceReduction")).split("(")[0])
    elif hi.get("priceChange"):
        cut = str(abs(int(money(hi.get("priceChange")) or 0))) if (money(hi.get("priceChange")) or 0) < 0 else ""
    mk = (it.get("marketingStatusSimplifiedCd") or "")
    sold_ms = hi.get("dateSold") or hi.get("lastSoldDate")
    sold = ""
    if sold_ms:
        try:
            sold = datetime.datetime.fromtimestamp(float(sold_ms) / 1000.0, datetime.timezone.utc).strftime("%m/%d/%Y")
        except Exception:
            sold = str(sold_ms)
    ac = acres_from(it, hi)
    return {"zpid": z, "address": it.get("address") or hi.get("streetAddress") or "", "city": hi.get("city") or it.get("addressCity") or "",
            "zip": hi.get("zipcode") or it.get("addressZipcode") or "", "price": price, "acres": ac,
            "ppa": round(price / ac) if price and ac else None,
            "days_on_market": dom, "price_cut": int(cut) if cut.isdigit() else 0,
            "status": it.get("statusText") or hi.get("homeStatus") or "", "mkt": mk,
            "fsbo": 1 if "owner" in mk.lower() else 0, "brokerage": it.get("brokerName") or "",
            "url": it.get("detailUrl") or ("https://www.zillow.com/homedetails/%s_zpid/" % z),
            "lat": hi.get("latitude"), "lng": hi.get("longitude"), "assessed": money(hi.get("taxAssessedValue")),
            "date_sold": sold, "flex": flex[:120]}


def score(r):
    s = 0.0
    if r.get("days_on_market"):
        s += min(r["days_on_market"] / 30.0, 10)
    s += 3 if r.get("price_cut") else 0
    s += 2 if r.get("fsbo") else 0
    s += 2 * len(r.get("kw") or [])
    return round(s, 1)


def parse_detail(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html or "", re.S)
    if not m:
        raise SiteChanged("listing data (__NEXT_DATA__)", "zillow listing page")
    d = json.loads(m.group(1))
    g = d["props"]["pageProps"]["componentProps"].get("gdpClientCache")
    if isinstance(g, str):
        g = json.loads(g)
    if not g:
        raise SiteChanged("gdpClientCache", "zillow listing page")
    prop = None
    for v in g.values():
        prop = (v or {}).get("property") or v
        if prop and "attributionInfo" in prop or prop and "zpid" in prop:
            break
    if not prop:
        raise SiteChanged("property block", "zillow listing page")
    at = prop.get("attributionInfo") or {}
    rf = prop.get("resoFacts") or {}
    ds = prop.get("datePosted")
    try:
        listed = datetime.datetime.fromtimestamp(float(ds) / 1000.0, datetime.timezone.utc).strftime("%m/%d/%Y") if ds else ""
    except Exception:
        listed = ""
    return {"agent": at.get("agentName") or "", "agent_phone": at.get("agentPhoneNumber") or "",
            "agent_email": at.get("agentEmail") or "", "brokerage": at.get("brokerName") or "",
            "broker_phone": at.get("brokerPhoneNumber") or "", "mls_id": at.get("mlsId") or prop.get("mlsid") or "",
            "mls_name": at.get("mlsName") or "", "listing_date": listed,
            "price_change": prop.get("priceChange"), "price_change_date": prop.get("priceChangeDateString") or "",
            "description": (prop.get("description") or "")[:4000], "parcel": rf.get("parcelNumber") or prop.get("parcelId") or "",
            "zoning": rf.get("zoning") or "", "price_history": prop.get("priceHistory") or [],
            "tax_rate": prop.get("propertyTaxRate"), "property": {k: prop.get(k) for k in
                ("zpid", "address", "price", "homeStatus", "lotSize", "datePosted", "daysOnZillow", "priceChange",
                 "priceChangeDate", "mlsid", "attributionInfo", "resoFacts", "description", "latitude", "longitude",
                 "taxAssessedValue", "lastSoldPrice") if k in prop}}


# ------------------------------------------------------------------ tiling with checkpoint
def tile_key(county, bb):
    return "tile:%s:%.4f,%.4f,%.4f,%.4f" % (county, bb["north"], bb["south"], bb["east"], bb["west"])


def split4(bb):
    mlat = (bb["north"] + bb["south"]) / 2
    mlng = (bb["east"] + bb["west"]) / 2
    return [{"north": bb["north"], "south": mlat, "east": mlng, "west": bb["west"]},
            {"north": bb["north"], "south": mlat, "east": bb["east"], "west": mlng},
            {"north": mlat, "south": bb["south"], "east": mlng, "west": bb["west"]},
            {"north": mlat, "south": bb["south"], "east": bb["east"], "west": mlng}]


def harvest(job, z, cname, region, bb0, mode, doz, raw_path, seen_ids, flt=None):
    """Walk the tile tree. Every finished tile is checkpointed, rows appended to raw jsonl."""
    stack = [(bb0, 0)]
    tiles_done = 0
    while stack:
        bb, depth = stack.pop()
        key = tile_key(cname, bb)
        st = job.checkpoint.get(key)
        if st.get("complete") and not st.get("split"):
            continue
        if st.get("complete") and st.get("split"):
            stack.extend((c, depth + 1) for c in split4(bb))
            continue
        d = z.search(payload_for(region, bb, mode, doz, 1, flt))
        res = (d.get("cat1") or {}).get("searchResults") or {}
        total = ((d.get("categoryTotals") or {}).get("cat1") or {}).get("totalResultCount")
        if total is None:
            total = (d.get("cat1") or {}).get("searchList", {}).get("totalResultCount", 0)
        total = int(total or 0)
        if total > CAP and depth < MAX_DEPTH:
            job.checkpoint.set(key, complete=True, split=True, total=total)
            job.log("  tile has %d results (over Zillow's cap) - splitting into 4" % total)
            stack.extend((c, depth + 1) for c in split4(bb))
            continue
        pages = ((d.get("cat1") or {}).get("searchList") or {}).get("totalPages") or 1
        items = list(res.get("listResults") or [])
        for pg in range(2, int(pages) + 1):
            try:
                dd = z.search(payload_for(region, bb, mode, doz, pg, flt))
            except NetDown:
                raise
            except Blocked:
                raise
            items += list((((dd.get("cat1") or {}).get("searchResults") or {}).get("listResults")) or [])
        new = 0
        with open(raw_path, "a", encoding="utf-8") as f:
            for it in items:
                try:
                    zp = str(it.get("zpid") or "")
                    if not zp or zp in seen_ids:
                        continue
                    seen_ids.add(zp)
                    f.write(json.dumps(it, ensure_ascii=False) + "\n")
                    new += 1
                except Exception as e:
                    job.record_error(it.get("zpid", "?"), "tile-row", e)
        job.checkpoint.set(key, complete=True, split=False, total=total, new=new)
        tiles_done += 1
        job.log("  %s: tile done - %d results (%d new), %d listings so far" % (cname, total, new, len(seen_ids)))
    return tiles_done


# ------------------------------------------------------------------ outputs
def acres_filter(r, min_ac, max_price):
    if min_ac and (r.get("acres") is None or r["acres"] < min_ac):
        return False
    if max_price and r.get("price") and r["price"] > max_price:
        return False
    return True


def write_csv(path, rows, cols):
    tmp = path + ".part"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") if r.get(c) is not None else "" for c in cols])
    os.replace(tmp, path)


def save_xlsx(wb, path):
    try:
        wb.save(path)
        return path
    except PermissionError:
        alt = path.replace(".xlsx", "_%s.xlsx" % time.strftime("%H%M%S"))
        wb.save(alt)
        return alt


LIST_COLS = ["motivation_score", "county", "address", "city", "zip", "acres", "list_price", "opening_offer_50pct", "days_on_market",
             "price_cuts", "last_price_change", "fsbo", "flags", "agent", "agent_phone", "agent_email", "brokerage", "broker_phone",
             "mls_id", "parcel", "zoning", "listing_date", "url", "zpid", "folder"]
IMPORT_COLS = ["url", "address", "zip", "price", "acres", "days_on_market", "price_cuts", "status", "agent", "brokerage",
               "agent_phone", "agent_email", "price_history"]


def write_listing_outputs(job, cname, base, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    os.makedirs(base, exist_ok=True)
    rows = sorted(rows, key=lambda r: -r["motivation_score"])
    wb = Workbook()
    ws = wb.active
    ws.title = "Listings"
    ws.append(LIST_COLS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
    for r in rows:
        ws.append([r.get(c, "") if r.get(c) is not None else "" for c in LIST_COLS])
        if r.get("url"):
            ws.cell(ws.max_row, LIST_COLS.index("url") + 1).hyperlink = r["url"]
        if r.get("folder"):
            ws.cell(ws.max_row, LIST_COLS.index("folder") + 1).hyperlink = r["folder"]
    ws.freeze_panes = "A2"
    ag = wb.create_sheet("Agents")
    ag.append(["agent", "agent_phone", "brokerage", "broker_phone", "motivated_listings", "total_list_price", "addresses"])
    groups = {}
    for r in rows:
        if r.get("motivated"):
            groups.setdefault((r.get("agent") or "(open the listing for agent)", r.get("brokerage") or ""), []).append(r)
    for (a, b), g in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        ag.append([a, g[0].get("agent_phone", ""), b, g[0].get("broker_phone", ""), len(g),
                   sum(x.get("price") or 0 for x in g), " | ".join(x["address"] for x in g)[:2500]])
    for c in ag[1]:
        c.font = Font(bold=True)
    x = save_xlsx(wb, os.path.join(base, "ZILLOW_LAND_%s.xlsx" % safe(cname)))
    imp = []
    for r in rows:
        imp.append({"url": r["url"], "address": r["address"], "zip": r["zip"], "price": r.get("price"), "acres": r.get("acres"),
                    "days_on_market": r.get("days_on_market"), "price_cuts": 1 if r.get("price_cut") else 0,
                    "status": r.get("status"), "agent": r.get("agent"), "brokerage": r.get("brokerage"),
                    "agent_phone": r.get("agent_phone"), "agent_email": r.get("agent_email"),
                    "price_history": r.get("price_change_date", "")})
    c = os.path.join(base, "ZILLOW_LAND_%s.csv" % safe(cname))
    write_csv(c, imp, IMPORT_COLS)
    job.log("saved %s" % x)
    return x


def median(v):
    v = [a for a in v if a is not None]
    return round(statistics.median(v), 3) if v else ""


def write_sold_outputs(job, cname, base, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    os.makedirs(base, exist_ok=True)
    cols = ["date_sold", "address", "city", "zip", "acres", "sold_price", "price_per_acre", "assessed", "url", "zpid"]
    rows = sorted(rows, key=lambda r: (r.get("date_sold") or ""), reverse=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Sold comps"
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
    for r in rows:
        ws.append([r.get("date_sold"), r["address"], r["city"], r["zip"], r.get("acres"), r.get("price"), r.get("ppa"),
                   r.get("assessed"), r["url"], r["zpid"]])
        ws.cell(ws.max_row, 9).hyperlink = r["url"]
    ws.freeze_panes = "A2"
    st = wb.create_sheet("Stats")
    st.append(["group", "sold_count", "median_price", "median_acres", "median_price_per_acre", "min_price", "max_price"])

    def line(name, g):
        p = [x["price"] for x in g if x.get("price")]
        st.append([name, len(g), median(p), median([x.get("acres") for x in g]), median([x.get("ppa") for x in g]),
                   min(p) if p else "", max(p) if p else ""])
    line("ALL", rows)
    bands = [("under 0.25 ac", 0, .25), ("0.25-0.5 ac", .25, .5), ("0.5-1 ac", .5, 1), ("1-5 ac", 1, 5), ("5-20 ac", 5, 20),
             ("20+ ac", 20, 1e9)]
    for n, a, b in bands:
        g = [x for x in rows if x.get("acres") is not None and a <= x["acres"] < b]
        if g:
            line(n, g)
    zips = {}
    for x in rows:
        zips.setdefault(x.get("zip") or "?", []).append(x)
    for zc, g in sorted(zips.items(), key=lambda kv: -len(kv[1]))[:25]:
        line("zip " + zc, g)
    for c in st[1]:
        c.font = Font(bold=True)
    x = save_xlsx(wb, os.path.join(base, "ZILLOW_SOLD_%s.xlsx" % safe(cname)))
    write_csv(os.path.join(base, "ZILLOW_SOLD_%s.csv" % safe(cname)), rows,
              ["date_sold", "address", "city", "zip", "acres", "price", "ppa", "assessed", "url", "zpid"])
    job.log("saved %s" % x)
    return x


def _zp(line):
    m = re.search(r'"zpid": "?(\d+)', line or "")
    return m.group(1) if m else "?"


# ------------------------------------------------------------------ main
def parse_inputs(job):
    i = job.inputs
    st = (i.get("state") or "FL").strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", st):
        raise ValueError("State must be 2 letters (like FL), got %r" % st)
    cs = i.get("counties") or []
    if isinstance(cs, str):
        cs = [x for x in re.split(r"[,;\n]+", cs) if x.strip()]
    cs = [c.strip() for c in cs if c.strip()]
    if not cs:
        raise ValueError("Type at least one county (like Lee)")

    def num(k, d, f=float):
        v = i.get(k)
        if v in (None, ""):
            return d
        try:
            x = f(str(v).replace(",", "").replace("$", ""))
        except ValueError:
            raise ValueError("'%s' must be a number, got %r" % (k, v))
        if x < 0:
            raise ValueError("'%s' cannot be negative" % k)
        return x
    return {"state": st, "counties": cs, "min_dom": int(num("min_dom", 90, float)), "min_acres": num("min_acres", 0.0),
            "min_price": int(num("min_price", 0, float)), "max_price": int(num("max_price", 0, float)), "max_details": int(num("max_details", 150, float)),
            "days": int(num("days", 90, float)), "folders_all": str(i.get("folders_all", "")).lower() in ("1", "true", "yes", "y")}


def doz_value(days):
    return "30" if days <= 30 else "90" if days <= 90 else "6m" if days <= 180 else "12m"


def main(job):
    try:
        p = parse_inputs(job)
    except ValueError as e:
        job.log("INPUT PROBLEM: %s" % e)
        return job.finish(8, "Nothing was searched: %s" % e)
    mode = job.d["mode"]
    table = load_counties()
    cache_p = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "READYLAND", "zillow_regions.json")
    os.makedirs(os.path.dirname(cache_p), exist_ok=True)
    try:
        cache = json.load(open(cache_p, encoding="utf-8"))
    except Exception:
        cache = {}
    z = Z(job)
    total_rows = total_folders = 0
    partial = False
    blocked = None
    notes = []
    try:
        for ci, cname_in in enumerate(p["counties"], 1):
            c = find_county(table, p["state"], cname_in)
            if not c:
                job.record_error(cname_in, "county-lookup", ValueError("no county called %r in %s" % (cname_in, p["state"])))
                notes.append("%s: county not found" % cname_in)
                continue
            cname = re.sub(r"\s+(County|Parish|Borough)$", "", c["name"])
            job.progress(ci - 1, len(p["counties"]), "%s county" % cname)
            raw_path = os.path.join(job.run_dir, "raw_%s.jsonl" % safe(cname))
            seen_ids = set()
            if os.path.exists(raw_path):
                for line in open(raw_path, encoding="utf-8"):
                    try:
                        seen_ids.add(str(json.loads(line).get("zpid")))
                    except Exception:
                        pass
            try:
                rid = z.region_id(c, p["state"], cache)
                if rid:
                    atomic_json(cache_p, cache)
                if not rid:
                    raise NoTileData("Zillow does not list a region for %s, %s" % (c["name"], p["state"]))
                job.log("%s County, %s: Zillow region %s - searching %s" % (cname, p["state"], rid,
                        "for-sale land" if mode == "listings" else "sold land (last %d days)" % p["days"]))
                harvest(job, z, cname, rid, bbox(c["lat"], c["lng"], c["sqmi"]), mode, doz_value(p["days"]), raw_path, seen_ids,
                        (p["min_acres"], p["min_price"], p["max_price"]))
            except (Blocked, NetDown) as e:
                partial = True
                blocked = e
                job.log("STOPPED search for %s: %s" % (cname, e))
            except GeoBlocked:
                raise
            except Exception as e:
                job.record_error(cname, "county-search", e)
                notes.append("%s: search failed (%s)" % (cname, str(e)[:60]))
                partial = True
            # ---- build rows from raw
            rows = []
            if os.path.exists(raw_path):
                for line in open(raw_path, encoding="utf-8"):
                    try:
                        it = json.loads(line)
                        r = norm_item(it, mode)
                        if TEST.startswith("badrecord:") and r["zpid"] == TEST.split(":", 1)[1]:
                            raise ValueError("TEST: simulated malformed record")
                        r["_raw"] = it
                        rows.append(r)
                    except Exception as e:
                        job.record_error(_zp(line), "row-parse", e)
            rows = [r for r in rows if acres_filter(r, p["min_acres"], p["max_price"])]
            if not rows:
                job.log("%s: 0 matching listings" % cname)
                notes.append("%s: 0 matching" % cname)
                if blocked:
                    break
                continue
            base = os.path.join(job.d["leads_root"], re.sub(r"[^A-Z0-9 ]", "", cname.upper()),
                                "ZILLOW_LAND" if mode == "listings" else "ZILLOW_SOLD", job.d["run_label"])
            if mode == "sold":
                for r in rows:
                    r.pop("_raw", None)
                write_sold_outputs(job, cname, base, rows)
                total_rows += len(rows)
                med = median([r.get("ppa") for r in rows])
                notes.append("%s: %d sold comps, median $/acre %s" % (cname, len(rows), med))
                if blocked:
                    break
                continue
            # ---- listings mode: flag, enrich, folders
            for r in rows:
                dom = r.get("days_on_market")
                r["stale"] = bool(dom is not None and dom >= p["min_dom"])
                r["kw"] = []
            for r in rows:
                r["motivated"] = bool(r["stale"] or r["price_cut"] or r["fsbo"])
                r["motivation_score"] = score(r)
            cand = sorted([r for r in rows if r["motivated"] or p["folders_all"]], key=lambda r: -r["motivation_score"])
            todo = cand[:p["max_details"]] if p["max_details"] else []
            job.log("%s: %d listings, %d motivated (stale>=%dd / price cut / FSBO); opening %d listing pages for agent phone"
                    % (cname, len(rows), sum(1 for r in rows if r["motivated"]), p["min_dom"], len(todo)))
            details = {}
            consec = 0
            for n, r in enumerate(todo, 1):
                k = "detail:" + r["zpid"]
                job.progress(n, len(todo), "%s listing pages" % cname)
                st = job.checkpoint.get(k)
                if st.get("complete") and st.get("detail"):
                    details[r["zpid"]] = st["detail"]
                    continue
                if blocked or consec >= 3:
                    partial = True
                    break
                try:
                    if TEST.startswith("badrecord:") and r["zpid"] == TEST.split(":", 1)[1]:
                        raise ValueError("TEST: simulated broken listing page")
                    if TEST == "slow":
                        time.sleep(4)
                    page = z.fx.get(r["url"])
                    d = parse_detail(page.html)
                    details[r["zpid"]] = d
                    job.checkpoint.set(k, complete=True, detail=d)
                    consec = 0
                except GeoBlocked:
                    raise
                except Blocked as e:
                    consec += 1
                    job.record_error(r["zpid"], "listing-page", e)
                except SiteChanged as e:
                    job.record_error(r["zpid"], "listing-page", e)
                except Exception as e:
                    job.record_error(r["zpid"], "listing-page", e)
            for r in rows:
                d = details.get(r["zpid"]) or {}
                if d:
                    r.update({k2: d.get(k2, "") for k2 in ("agent", "agent_phone", "agent_email", "broker_phone", "mls_id", "parcel",
                                                           "zoning", "listing_date", "price_change_date")})
                    r["brokerage"] = d.get("brokerage") or r.get("brokerage")
                    desc = (d.get("description") or "").upper()
                    r["kw"] = sorted({v for kx, v in KEYWORDS.items() if kx in desc})
                    pc = d.get("price_change")
                    if isinstance(pc, (int, float)) and pc < 0 and not r["price_cut"]:
                        r["price_cut"] = int(abs(pc))
                    r["motivated"] = bool(r["stale"] or r["price_cut"] or r["fsbo"] or r["kw"])
                    r["motivation_score"] = score(r)
                r["list_price"] = r.get("price")
                r["opening_offer_50pct"] = int(r["price"] * 0.5) if r.get("price") else ""
                r["price_cuts"] = 1 if r["price_cut"] else 0
                r["last_price_change"] = r.get("price_change_date") or (("-$%d" % r["price_cut"]) if r["price_cut"] else "")
                r["county"] = cname
                fl = []
                if r["stale"]:
                    fl.append("STALE_%dD" % (r.get("days_on_market") or 0))
                if r["price_cut"]:
                    fl.append("PRICE_CUT")
                if r["fsbo"]:
                    fl.append("FSBO")
                fl += r["kw"]
                if r.get("acres") and r["acres"] >= 5:
                    fl.append("ACREAGE")
                r["flags"] = "; ".join(fl)
            made = 0
            for r in sorted([x for x in rows if x["motivated"] or p["folders_all"]], key=lambda x: -x["motivation_score"]):
                try:
                    already = job.seen.get(cname, r["zpid"])
                    folder = os.path.join(base, "%s__%s" % (safe(r["address"], 70), safe_num(r["zpid"])))
                    os.makedirs(folder, exist_ok=True)
                    atomic_json(job.doc_path(folder, r["zpid"], 1, "ZILLOW LISTING", ".json"), r["_raw"])
                    nd = 1
                    d = details.get(r["zpid"])
                    if d:
                        atomic_json(job.doc_path(folder, r["zpid"], 2, "ZILLOW DETAIL", ".json"), d["property"] | {"agent": d["agent"],
                                    "agent_phone": d["agent_phone"], "brokerage": d["brokerage"], "broker_phone": d["broker_phone"]})
                        nd = 2
                    r["folder"] = folder
                    row = {"county": cname, "state": p["state"], "source": "ZILLOW_LAND", "record_number": r["zpid"],
                           "record_type": "Land listing", "filed_date": r.get("listing_date") or "",
                           "subject_name": r["address"], "petitioner_name": r.get("agent", ""),
                           "petitioner_address": r.get("brokerage", ""), "attorney": "", "attorney_phone": "",
                           "property": "%s (%s ac)" % (r["address"], r.get("acres")),
                           "phones": "; ".join(x for x in (r.get("agent_phone"), r.get("broker_phone")) if x),
                           "emails": r.get("agent_email", ""), "amount": str(int(r["price"])) if r.get("price") else "",
                           "flags": r["flags"], "status": "ACTIVE", "folder_path": folder, "docs": str(nd), "url": r["url"],
                           "engine": "zillow_land",
                           "extra": json.dumps({"acres": r.get("acres"), "days_on_market": r.get("days_on_market"),
                                                "opening_offer_50pct": r["opening_offer_50pct"], "mls_id": r.get("mls_id"),
                                                "motivation_score": r["motivation_score"], "zip": r["zip"]})}
                    job.emit_lead(row)
                    job.seen.mark(cname, r["zpid"], folder, True)
                    made += 1
                except PermissionError as e:
                    job.record_error(r["zpid"], "folder", e)
                except Exception as e:
                    job.record_error(r["zpid"], "folder", e)
            for r in rows:
                r.pop("_raw", None)
            write_listing_outputs(job, cname, base, rows)
            total_rows += len(rows)
            total_folders += made
            notes.append("%s: %d listings, %d motivated, %d folders, %d with agent phone" % (
                cname, len(rows), sum(1 for x in rows if x["motivated"]), made, sum(1 for x in rows if x.get("agent_phone"))))
            if blocked:
                break
        job.progress(len(p["counties"]), len(p["counties"]), "done")
    finally:
        z.close()
    txt = "; ".join(notes) or "0 matching listings"
    if blocked and not total_rows:
        reason = ("Zillow blocked the search" if isinstance(blocked, Blocked) else "the internet dropped")
        job.log("STOPPED: %s. %s" % (reason, blocked.advice))
        return job.finish(blocked.code, "%s - %s" % (reason, blocked.advice))
    if partial or blocked:
        return job.finish(4, "PARTIAL - " + txt + " - pick RESUME to finish (finished tiles are kept)")
    if job.errors.n:
        txt += " (%d records skipped, see errors.csv)" % job.errors.n
    return job.finish(0, txt)


if __name__ == "__main__":
    sys.exit(Job.from_argv().run(main))
