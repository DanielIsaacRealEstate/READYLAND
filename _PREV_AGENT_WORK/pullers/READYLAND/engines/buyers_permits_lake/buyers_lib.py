"""READYLAND buyer-puller library (shared by buyers_permits_<county> engines).
Read-only public portal use. No credentials are needed or read by this module.
Sources: county/city permit portals (Accela ACA, EnerGov ArcGIS feeds, Lake County
permit reports), county GIS parcel/sales layer, FL DOR NAL/SDF roll files, Sunbiz."""
import csv, html, io, json, os, re, time, zipfile, datetime as dt
import pandas as pd
import urllib.parse
import rl_fetch
PROXY = None          # engine sets B.PROXY = job.proxy
LOG = print           # engine sets B.LOG = job.log
_SESS = {}
def session(fresh=False):
    """Scrapling FetcherSession (via rl_fetch / core.fetch). fresh=True gives a new cookie jar (ASP.NET postbacks)."""
    if fresh: return rl_fetch.http_session(proxy=PROXY, log=LOG)
    if "s" not in _SESS: _SESS["s"] = rl_fetch.http_session(proxy=PROXY, log=LOG)
    return _SESS["s"]

UA_SLEEP = 0.7
# ---------------------------------------------------------------- names
NATIONAL = r"HORTON|FORESTAR|LENNAR|MILLROSE|PULTE|DEL WEBB|CENTEX|MERITAGE|\bLGI\b|ADAMS HOMES|MARONDA|HOLIDAY BUILDERS|\bKB HOME|TAYLOR MORRISON|M/I HOMES|\bM I HOMES|\bMI HOMES|DREAM FINDERS|\bDFH\b|\bNVR\b|RYAN HOMES|\bTOLL\b|HOVNANIAN|CENTURY COMMUNITIES|STARLIGHT HOMES|RICHMOND AMERICAN|MATTAMY|ASHTON (WOODS|ORLANDO|TAMPA|DALLAS)|WEEKLEY|HIGHLAND HOMES|GL HOMES|\bICI HOMES|PARK SQUARE|DIVOSTA|STANLEY MARTIN|SHEA HOMES|TRI POINTE|BEAZER|\bWILLIAMS HOMES|NEAL COMMUNITIES|SMITH DOUGLAS|LANDSEA|CLAYTON PROPERTIES|DAN RYAN|PERRY HOMES|SEKISUI|\bMDC\b|CARDEL|MINTO|KOLTER|JOHN WIELAND|STOCK DEVELOPMENT"
LANDBANK = r"\bKL LB|KLLB|\bAIV\b|LOT OPTION|LAND BK|LAND BANK|\bLB LLC\b|VARDE|KENNEDY LEWIS|AMERICAN HOMES 4 RENT|\bAMH\b|INVITATION HOMES|\bIH\d|PROGRESS RESIDENTIAL|TRICON|\bSFR\b|BUILD TO RENT|\bBTR\b|NEXMETRO|OPENDOOR|SLATE NON|RESZI|PBSFR"
ENTITY = r"\bLLC\b|\bL L C\b|\bINC\b|\bCORP|\bLP\b|\bLTD\b|\bLLLP\b|HOMES|BUILDER|CONSTRUCT|DEVELOP|HOLDINGS|INVEST|PROPERT|REALTY|VENTURE|PARTNERS|\bCO\b|COMPANY|GROUP|ENTERPRISE|CAPITAL|\bLAND\b|\bFUND\b"
GOV = r"COUNTY|CITY OF|STATE OF|SCHOOL BOARD|UNITED STATES|BOARD OF|DISTRICT|HOMEOWNERS|ASSOCIATION|ASSN|\bPOA\b|\bHOA\b|TIITF|TRUSTEES OF|AUTHORITY|\bDEPT\b|MUNICIPAL|\bCDD\b|HABITAT FOR HUMANITY"
BUILDERISH = r"HOMES|BUILD|CONSTRUCT|DEVELOP|COMMUNIT|RESIDENTIAL|CONTRACT"

def norm(n):
    n = html.unescape(str(n or "")).upper().strip()
    n = re.sub(r"[.,]", " ", n); n = re.sub(r"\s*-\s*", " ", n); n = re.sub(r"\s+", " ", n).strip()
    n = re.sub(r"^D\s?R HORTON.*", "D R HORTON INC", n)
    n = re.sub(r"^LENNAR HOMES.*", "LENNAR HOMES LLC", n)
    n = re.sub(r"\bDBA\b.*", "", n).strip()
    n = re.sub(r"\b(L L C)\b", "LLC", n)
    return n

def key(n):
    k = re.sub(r"\b(LLC|INC|CORP|CORPORATION|CO|COMPANY|LP|LTD|LLLP|OF FLORIDA|OF FL|FLORIDA|FL)\b", " ", norm(n))
    return re.sub(r"[^A-Z0-9]", "", k)[:40]

def classify(n):
    n = norm(n)
    if not n: return "unknown"
    if re.search(GOV, n): return "gov/nonprofit"
    if re.search(NATIONAL, n): return "national"
    if re.search(LANDBANK, n): return "landbank/BTR/iBuyer"
    if re.search(ENTITY, n): return "entity"
    return "individual"

def tier(cls, n12):
    if cls == "national": return "NATIONAL"
    if cls.startswith("landbank"): return "LANDBANK/BTR"
    if cls in ("gov/nonprofit", "individual", "unknown"): return cls.upper()
    if n12 > 50: return "LARGE LOCAL"
    if n12 >= 5: return "SMALL/MID - CALL FIRST"
    return "MICRO (<5)"

PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?([2-9]\d{2})\)?[\s.-]?(\d{3})[\s.-]?(\d{4})(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
def phones(t): return sorted({"%s-%s-%s" % m for m in PHONE.findall(t or "")})
BAD_MAIL = ("accela.com", ".png", ".gif", "leegov.com", "lakecountyfl.gov", "capecoral.gov", "floridarevenue.com")
def emails(t): return sorted({e.lower() for e in EMAIL.findall(t or "") if not e.lower().endswith(BAD_MAIL)})

def text(h):
    h = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h or "", flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))).strip()

def daterange_chunks(d0, d1, days=7):
    a = d0
    while a <= d1:
        b = min(d1, a + dt.timedelta(days=days - 1)); yield a, b; a = b + dt.timedelta(days=1)

# ---------------------------------------------------------------- ArcGIS
def arcgis(url, where, fields="*", order="OBJECTID", page=1000, log=print):
    rows, off, s = [], 0, session()
    while True:
        r = s.post(url + "/query", data={"where": where, "outFields": fields, "returnGeometry": "false",
                   "resultOffset": off, "resultRecordCount": page, "orderByFields": order, "f": "json"}, timeout=120).json()
        if "error" in r: raise RuntimeError("ArcGIS error %s" % r["error"])
        f = [x["attributes"] for x in r.get("features", [])]; rows += f; off += len(f)
        if not f or (len(f) < page and not r.get("exceededTransferLimit")): break
    return pd.DataFrame(rows)

def ms2date(v):
    try: return dt.datetime.utcfromtimestamp(int(v) / 1000).strftime("%m/%d/%Y")
    except Exception: return ""

# ---------------------------------------------------------------- Accela ACA
ACA = "https://aca-prod.accela.com"
def _hidden(t): return {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', t)}

def aca_export(agency, module, start, end, log=print):
    """Date-range general search -> CSV export (Record Number, Address, Description, Status...)."""
    s = session(fresh=True); url = f"{ACA}/{agency}/Cap/CapHome.aspx?module={module}&TabName={module}"
    t = s.get(url, timeout=60).text
    d = _hidden(t); P = "ctl00$PlaceHolderMain$generalSearchForm$"
    d.update({P + "txtGSStartDate": start, P + "txtGSEndDate": end, "__EVENTTARGET": "ctl00$PlaceHolderMain$btnNewSearch", "__EVENTARGUMENT": ""})
    hdr = {"Referer": url, "Origin": ACA}
    t = s.post(url, data=d, timeout=180, headers=hdr).text
    if "gdvPermitList" not in t:
        if re.search(r"returned no results|No records found", t, re.I): return pd.DataFrame()
        raise RuntimeError("ACA search page not usable (%s %s-%s)" % (agency, start, end))
    d = _hidden(t); tgt = "ctl00$PlaceHolderMain$dgvPermitList$gdvPermitList$gdvPermitListtop4btnExport"
    d.update({"ctl00$ScriptManager1": "ctl00$PlaceHolderMain$dgvPermitList$updatePanel|" + tgt, "__EVENTTARGET": tgt, "__EVENTARGUMENT": "", "__ASYNCPOST": "true"})
    s.post(url, data=d, timeout=300, headers=dict(hdr, **{"X-MicrosoftAjax": "Delta=true", "X-Requested-With": "XMLHttpRequest"}))
    c = s.get(f"{ACA}/{agency}/Export2CSV.ashx?flag={int(time.time())%3600}", timeout=300, headers={"Referer": url}).content
    df = pd.read_csv(io.BytesIO(c), dtype=str)
    return df.loc[:, ~df.columns.str.startswith("Unnamed")]

def aca_detail(agency, module, number):
    """Open one record by number -> (detail_url, html, parsed dict)."""
    s = session(fresh=True); url = f"{ACA}/{agency}/Cap/CapHome.aspx?module={module}&TabName={module}"
    t = s.get(url, timeout=60).text
    d = _hidden(t); P = "ctl00$PlaceHolderMain$generalSearchForm$"
    d.update({P + "txtGSPermitNumber": number, "__EVENTTARGET": "ctl00$PlaceHolderMain$btnNewSearch", "__EVENTARGUMENT": ""})
    r = s.post(url, data=d, timeout=120, headers={"Referer": url, "Origin": ACA})
    h = r.text; x = text(h); out = {"detail_url": str(r.url)}
    def grab(label, stop):
        m = re.search(re.escape(label) + r"\s*(.*?)\s*(?:" + stop + ")", x)
        return m.group(1).strip() if m else ""
    lp = grab("Licensed Professional:", r"Project Description:|Related Contacts|$")
    out["licensed_professional"] = lp
    m = re.search(r"\b(C[BRG]C\d{5,7}|[A-Z]{2,3}\d{6,7})\b", lp); out["license_no"] = m.group(1) if m else ""
    lpn = re.split(r"\s\d{1,6}\s", lp)[0] if lp else ""
    words = lpn.split()
    # LP block = "FIRST LAST COMPANY ...": company = words after the 2-3 word person name
    out["contractor_person"] = " ".join(words[:2]); out["contractor_company"] = " ".join(words[2:]) or lpn
    ap = grab("Applicant:", r"Licensed Professional:|Project Description:|$"); out["applicant"] = ap
    apn = re.split(r"\s\d{1,6}\s|\sPO BOX|\sP O BOX", ap, flags=re.I)[0] if ap else ""
    out["applicant_company"] = " ".join(apn.split()[2:]) if re.search(ENTITY, apn.upper()) else ""
    out["parcel"] = grab("Parcel Number:", r"\*|Block:|Lot:|$").replace(" ", "")
    out["subdivision"] = grab("Subdivision:", r"PLANNINGCOMMUNITY:|MUNICODE:|Fees|$")
    out["community"] = grab("PLANNINGCOMMUNITY:", r"MUNICODE:|$")
    v = re.search(r"(?:Est\. Const\. Value|Job Value|Construction Value)[^:]*:\s*\$?([\d,\.]+)", x); out["value"] = v.group(1).replace(",", "") if v else ""
    rt = re.search(re.escape(number) + r"\s*:\s*([^:]{3,60}?)\s+Record Status", x); out["record_type"] = rt.group(1).strip() if rt else ""
    out["phones"] = "; ".join(phones(lp + " " + ap + " " + grab("Contact information", r"Application Information|$")))
    out["emails"] = "; ".join(emails(x))
    return out["detail_url"], h, out

# ---------------------------------------------------------------- FL DOR roll (statewide, lags 1-3 months)
DOR = "https://floridarevenue.com/property/dataportal"
DOR_DIR = "/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files"
def dor_files(kind, county_no, cache):
    """Download newest DOR NAL or SDF zip for a county number (e.g. 46 Lee, 45 Lake). Returns path."""
    s = session(); os.makedirs(cache, exist_ok=True)
    subs = s.get(f"{DOR}/_api/web/GetFolderByServerRelativeUrl('{DOR_DIR}/{kind}')/Folders?$select=Name", headers={"Accept": "application/json;odata=nometadata"}, timeout=60).json()["value"]
    for sub in sorted([x["Name"] for x in subs], key=lambda n: (n[:4], n[-1] == "F"), reverse=True):
        fl = s.get(f"{DOR}/_api/web/GetFolderByServerRelativeUrl('{DOR_DIR}/{kind}/{sub}')/Files?$select=Name,Length", headers={"Accept": "application/json;odata=nometadata"}, timeout=60).json()["value"]
        hit = [f for f in fl if re.search(r"\b%d\b" % int(county_no), f["Name"])]
        if hit:
            name = hit[0]["Name"]; p = os.path.join(cache, name)
            if not (os.path.exists(p) and os.path.getsize(p) == int(hit[0]["Length"])):
                c = s.get(f"https://floridarevenue.com{DOR_DIR}/{kind}/{sub}/" + name.replace(" ", "%20"), timeout=900).content
                if len(c) != int(hit[0]["Length"]): raise RuntimeError("DOR download incomplete (%d of %s bytes) - Resume" % (len(c), hit[0]["Length"]))
                with open(p + ".part", "wb") as fo: fo.write(c)
                os.replace(p + ".part", p)
            return p, f"https://floridarevenue.com{DOR_DIR}/{kind}/{sub}/" + name.replace(" ", "%20")
    raise RuntimeError("DOR %s file not found for county %s" % (kind, county_no))

def read_zip_csv(p, usecols=None):
    z = zipfile.ZipFile(p); return pd.read_csv(z.open(z.namelist()[0]), dtype=str, usecols=usecols, encoding="latin1")

# ---------------------------------------------------------------- Sunbiz principals
def sunbiz(name, cache_dir=None):
    """Return dict(status, doc_number, principals, registered_agent, address, url, html) or status=BLOCKED."""
    s = _SESS.get("sb") or _SESS.setdefault("sb", rl_fetch.http_session(proxy=PROXY, log=LOG, retries=0, backoff=False)); q = norm(name)
    u = "https://search.sunbiz.org/Inquiry/CorporationSearch/SearchResults?inquiryType=EntityName&searchNameOrder=%s&searchTerm=%s" % (re.sub(r"[^A-Z0-9]", "", q), urllib.parse.quote(q))
    try:
        r = s.get(u, timeout=40)
    except rl_fetch.Blocked as e:
        return {"status": "BLOCKED %s" % str(e)[:40], "url": u}
    except Exception as e:
        return {"status": "ERROR %s" % str(e)[:60], "url": u}
    if r.status_code != 200 or "Just a moment" in r.text:
        return {"status": "BLOCKED %s" % r.status_code, "url": u}
    m = re.search(r'<a href="(/Inquiry/CorporationSearch/SearchResultDetail\?[^"]+)"[^>]*>([^<]+)</a>', r.text)
    if not m: return {"status": "NOT FOUND", "url": u}
    du = "https://search.sunbiz.org" + html.unescape(m.group(1)); time.sleep(UA_SLEEP)
    try: h = s.get(du, timeout=40).text
    except Exception as e: return {"status": "ERROR detail %s" % str(e)[:60], "url": du}
    x = text(h)
    def sec(a, b):
        mm = re.search(a + r"(.*?)" + b, x); return mm.group(1).strip() if mm else ""
    return {"status": "OK", "url": du, "html": h, "entity": m.group(2).strip(),
            "doc_number": sec(r"Document Number", r"FEI/EIN|Date Filed"),
            "status_text": sec(r"Status", r"Last Event|Principal Address"),
            "principal_address": sec(r"Principal Address", r"Changed|Mailing Address"),
            "registered_agent": sec(r"Registered Agent Name & Address", r"Name Changed|Address Changed|Officer|Authorized"),
            "principals": sec(r"(?:Officer/Director Detail|Authorized Person\(s\) Detail)", r"Annual Reports|Document Images")[:600]}

BUYER_QUESTIONS = [
    ("Where are you buying lots right now?", "cities / ZIPs / subdivisions; any areas you avoid"),
    ("What lot size do you need?", "min frontage x depth, sq ft or acres; corner / oversize OK?"),
    ("What price range per lot?", "price for a cleared, buildable lot in your target ZIPs"),
    ("Utilities: water/sewer required, or well/septic OK?", "Cape Coral / Lehigh: city water+sewer vs well/septic changes price"),
    ("How fast can you close?", "days from signed contract; who is your title company"),
    ("Cash or terms?", "cash, hard money, or seller terms; earnest money amount"),
    ("How many lots a month do you buy?", "and how many more you want in the next 90 days"),
    ("Do you buy bulk packages?", "5-20 lot bundles; price per lot for a bundle"),
    ("Do you buy acreage to split / entitle?", "min acres, zoning, price per acre"),
    ("Assignment OK?", "will you close on an assigned contract / double close"),
    ("Title issues you will or won't take?", "probate, heirs, quiet title, tax deed lots"),
    ("Best contact and decision maker", "name, cell, email for new deals"),
]

def write_csv(path, rows, cols=None):
    """Atomic write; if the file is open in Excel (locked) write <name>_NEW.csv instead. Returns the path written."""
    if not rows: return ""
    cols = cols or list(dict.fromkeys(k for r in rows for k in r.keys()))
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader(); [w.writerow(r) for r in rows]
    try:
        os.replace(tmp, path); return path
    except PermissionError:
        alt = path[:-4] + "_NEW.csv"; os.replace(tmp, alt); return alt
