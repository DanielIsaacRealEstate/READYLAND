"""County configuration, Algolia account lookup, HTML parsing, tax-deed search."""
import base64
import json
import re
import time

import requests

ALGOLIA_APP = "0LWZO52LS2"
ALGOLIA_KEY = "298f67c997bc4bff5c560398528757c1"
ALGOLIA_HEADERS = {
    "x-algolia-application-id": ALGOLIA_APP,
    "x-algolia-api-key": ALGOLIA_KEY,
    "content-type": "application/json",
    "Referer": "https://county-taxes.net/",
    "Origin": "https://county-taxes.net",
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
}

COUNTIES = {
    "lake": {
        "name": "Lake",
        "index": "fl-lake.property_tax",
        "prefix": "lake",                       # key prefix + site path
        "iframe_host": "lake.county-taxes.com",
        "portal": "https://lake.county-taxes.com",
        "realtdm": "https://lake.realtdm.com",
        "roll": "tools/land_matcher/data/roll_Lake.sqlite",
    },
    "lee": {
        "name": "Lee",
        "index": "fl-lee.property_tax",
        "prefix": "lee",
        "iframe_host": "lee.county-taxes.com",
        "portal": "https://lee.county-taxes.com",
        "realtdm": "https://lee.realtdm.com",
        "roll": "tools/land_matcher/data/roll_Lee.sqlite",
    },
}

# Vacant / agricultural land-use codes as stored in the land_matcher rolls:
# zero-padded DOR code (00 vacant residential, 10 vacant commercial,
# 40 vacant industrial, 50-69 agricultural, 99 acreage not classified).
VACANT_UC = (("000", "010", "040")
             + tuple("05%d" % d for d in range(10))
             + tuple("06%d" % d for d in range(10))
             + ("099",))


def county_cfg(code):
    return COUNTIES[code]


# ---------------------------------------------------------------- algolia
def algolia_query(county_code, query, hits=20, page=0):
    cfg = county_cfg(county_code)
    body = {"requests": [{"indexName": cfg["index"], "query": query,
                          "hitsPerPage": hits, "page": page}]}
    r = requests.post("https://%s-dsn.algolia.net/1/indexes/*/queries" % ALGOLIA_APP.lower(),
                      headers=ALGOLIA_HEADERS, json=body, timeout=40)
    r.raise_for_status()
    return r.json()["results"][0]


def parcel_variants(parcel):
    """Lake '0322250600-000-12100', Lee '13-46-25-L2-12000.7350' and friends."""
    p = (parcel or "").strip().upper()
    out = [p]
    digits = re.sub(r"[^0-9A-Z]", "", p)
    if digits and digits != p:
        out.append(digits)
    if "-" in p:
        out.append(p.replace("-", " "))
        out.append(re.sub(r"[^0-9]", "", p))
    seen, uniq = set(), []
    for v in out:
        if v and v not in seen:
            seen.add(v)
            uniq.append(v)
    return uniq


def find_account(county_code, parcel):
    """Return the Real Estate account hit for a parcel, or None."""
    for q in parcel_variants(parcel):
        try:
            res = algolia_query(county_code, q, hits=10)
        except Exception:
            continue
        for h in res.get("hits") or []:
            if h.get("item_category") != "Real Estate":
                continue
            ext = (h.get("external_id") or "").upper()
            if ext == (parcel or "").strip().upper() or \
               re.sub(r"[^0-9A-Z]", "", ext) == re.sub(r"[^0-9A-Z]", "", parcel):
                return h
        # exact-ish fallback: only hit whose parcel normalises to ours
        want = re.sub(r"[^0-9A-Z]", "", parcel)
        for h in res.get("hits") or []:
            if h.get("item_category") == "Real Estate" and \
               re.sub(r"[^0-9A-Z]", "", (h.get("external_id") or "")) == want:
                return h
    return None


def account_uuid(hit):
    """Pull the parcel uuid out of the hit's public_url query string."""
    url = ((hit.get("custom_parameters") or {}).get("public_url") or "")
    m = re.search(r"[?&]parcel=([0-9a-fA-F-]{36})", url)
    return m.group(1).lower() if m else None


def account_key(county_code, uuid):
    raw = "%s:real_estate:parents:%s" % (county_cfg(county_code)["prefix"], uuid)
    return base64.b64encode(raw.encode()).decode()


def account_url(county_code, uuid):
    cfg = county_cfg(county_code)
    return "https://county-taxes.net/iframe-taxsys/%s/govhub/property-tax/%s" % (
        cfg["iframe_host"], account_key(county_code, uuid))


def public_account_url(county_code, uuid):
    cfg = county_cfg(county_code)
    return "https://county-taxes.net/%s/property-tax/%s" % (
        cfg["prefix"], account_key(county_code, uuid))


# ---------------------------------------------------------------- parsing
def _text(html):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)


def _money(s):
    try:
        return float(s.replace(",", "").replace("$", ""))
    except Exception:
        return None


def parse_account(html):
    """Parse the rendered account summary page.

    Returns dict: account, owner, situs, amount_due, total_due, paid_in_full,
    bills[{year, due, status, paid_amount, paid_on, receipt, bill_id}], text.
    """
    t = _text(html)
    out = {"account": "", "owner": "", "situs": "", "amount_due": None,
           "total_due": None, "paid_in_full": False, "bills": [], "text": t}

    m = re.search(r"Account\s*#\s*([0-9A-Za-z][0-9A-Za-z\-\.]{4,40})", t)
    if m:
        out["account"] = m.group(1).strip()
    m = re.search(r"Owner:\s*(.+?)\s+Situs:", t)
    if m:
        out["owner"] = m.group(1).strip()
    m = re.search(r"Situs:\s*(.+?)\s+(?:Parcel details|GIS|Property Appraiser|Get bills)", t)
    if m:
        out["situs"] = m.group(1).strip()

    if "paid in full" in t.lower():
        out["paid_in_full"] = True

    m = re.search(r"Amount due\s+\$([\d,]+\.\d\d)", t)
    if m:
        out["amount_due"] = _money(m.group(1))
    m = re.search(r"Total amount due\s+\$([\d,]+\.\d\d)", t)
    if m:
        out["total_due"] = _money(m.group(1))

    # bill ids in page order: .../bills/<uuid> and .../bills/<uuid>/print
    ids = []
    for m in re.finditer(r"/bills/([0-9a-fA-F\-]{20,40})(?:/print)?", html):
        if m.group(1) not in ids:
            ids.append(m.group(1))

    # split the history block into one chunk per "<year> <type> bill"
    chunks = re.split(r"(?=20\d\d\s+[A-Za-z][A-Za-z /]*?bill\b)", t)
    bills = []
    for c in chunks:
        m = re.match(r"(20\d\d)\s+([A-Za-z][A-Za-z /]*?bill)\b(.*)$", c, re.S)
        if not m:
            continue
        year = int(m.group(1))
        rest = m.group(3)
        money = re.findall(r"\$([\d,]+\.\d\d)", rest)
        due = _money(money[0]) if money else None
        paid_amt = _money(money[1]) if len(money) > 1 else None
        dm = re.search(r"(\d\d/\d\d/\d{4})", rest)
        st = re.search(r"\b(Paid|Unpaid|Delinquent|Due|Payment Due|Partial|Cancelled|Void)\b",
                       rest, re.I)
        status = st.group(1).title() if st else ""
        rm = re.search(r"Receipt\s*#\s*([0-9A-Za-z\-]+)", rest)
        if due is None:
            continue
        rec = {"year": year, "due": due, "status": status,
               "paid_amount": paid_amt,
               "paid_on": dm.group(1) if dm else "",
               "receipt": rm.group(1) if rm else "",
               "bill_id": ""}
        key = (year, due, status)
        if any((b["year"], b["due"], b["status"]) == key for b in bills):
            continue
        bills.append(rec)
    # attach bill ids in the order the rows appear
    for b, bid in zip(bills, ids):
        b["bill_id"] = bid
    out["bills"] = bills
    return out


def unpaid_bills(parsed):
    """Bills that are not marked Paid and still carry a balance."""
    out = []
    for b in parsed.get("bills") or []:
        if b["status"].lower().startswith("paid"):
            continue
        if b["due"] and b["due"] > 0:
            out.append(b)
    return out


# ---------------------------------------------------------------- tax deed
TDM_FIELDS = {
    "filterPageNumber": "1", "filterFiltered": "1", "sectionRouteCode": "",
    "isPublic": "1", "filtercasestatus": "", "filterPartyName": "",
    "filterCaseNumber": "", "filterParcelNumber": "", "filterAppNumber": "",
    "filterCertNumber": "", "filterPropAddress": "", "filterSaleDateStart": "",
    "filterSaleDateStop": "", "filterBalanceType": "", "filterCasesPerPage": "20",
}


def taxdeed_lookup(county_code, parcel, session=None):
    """Search the county's RealTDM public case list for a parcel.

    Returns dict: {"checked": bool, "found": bool, "cases": [...], "sale_date": str}
    Never raises: an unreachable site means checked=False.
    """
    cfg = county_cfg(county_code)
    res = {"checked": False, "found": False, "cases": [], "sale_date": ""}
    if not cfg.get("realtdm"):
        return res
    s = session or requests.Session()
    base = cfg["realtdm"].rstrip("/")
    try:
        s.headers.setdefault("User-Agent", ALGOLIA_HEADERS["User-Agent"])
        s.get(base + "/public/cases/list", timeout=45)
        data = dict(TDM_FIELDS)
        data["filterParcelNumber"] = parcel
        r = s.post(base + "/public/cases/list", data=data, timeout=60)
        if r.status_code >= 400:
            return res
        res["checked"] = True
        t = _text(r.text)
        if "NO CASES FOUND" in t.upper():
            return res
        # each card: "CASE #05418-2021 ACTIVE Date Created Sep 29, 2023 App Number ...
        #             Parcel Number 09-18-29-000300003600 Sale Date Jan 12, 2027"
        for chunk in re.split(r"(?=CASE\s*#)", t)[1:]:
            m = re.match(r"CASE\s*#\s*([0-9]{3,6}-[0-9]{4})\s*([A-Z][A-Z \-]*?)\s*Date Created", chunk)
            case = m.group(1) if m else ""
            status = (m.group(2).strip() if m else "")
            pm = re.search(r"Parcel Number\s*([0-9A-Z\-]+)", chunk)
            if not pm or re.sub(r"[^0-9A-Z]", "", pm.group(1)) != \
                    re.sub(r"[^0-9A-Z]", "", parcel):
                continue
            sm = re.search(r"Sale Date\s*([A-Z][a-z]{2} \d{1,2}, \d{4})", chunk)
            res["cases"].append({"case": case, "status": status,
                                 "sale_date": sm.group(1) if sm else ""})
        res["found"] = bool(res["cases"])
        for c in res["cases"]:
            if c.get("sale_date") and not res["sale_date"]:
                res["sale_date"] = c["sale_date"]
    except Exception:
        res["checked"] = False
    return res


def polite_sleep(base=1.5, jitter=1.0):
    import random
    time.sleep(base + random.random() * jitter)


def json_dumps(obj):
    return json.dumps(obj, ensure_ascii=False, default=str)
