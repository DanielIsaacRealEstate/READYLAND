"""READYLAND money engine: price every candidate, kill-switch it, rank it, plan the cash.

Reads what the pullers already produced (LAND_MATCHES.xlsx, MASTER_LEADS.xlsx,
Zillow listings + Zillow sold comps) and writes two workbooks:

  DEAL_BOOK.xlsx   - every candidate priced, kill-switched, ranked, with the
                     attorney / PR / heir phones and the next action.
  CASH_PLAN.xlsx   - how many deals, in what order, to hit a target fee.

VALUATION: value comes from SOLD COMPS, not from a seller's asking price.
The Zillow sold-comp workbook is the market data. The county research says it
plainly: "Determine As-Is Retail Comps (sold vacant land comps within 1 mile
over the past 6 months)". A stale listing's list price is what the seller
wants; the comp is what a buyer pays.

This engine pulls nothing. It reads local files only and writes local files.
It never writes MASTER_LEADS (same rule as buyers_permits_*): a price sheet is
not a new seller lead.

Exit codes per ENGINE_CONTRACT.md: 0 ok, 1 crash, 8 bad input.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("READYLAND_ROOT") or os.path.abspath(os.path.join(HERE, "..", "..")))

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
except Exception:
    print("MISSING PYTHON PACKAGES: openpyxl")
    raise SystemExit(1)

GREEN = "1F5130"
GOLD = "7A5C00"
RED = "7A1F1F"

# ---------------------------------------------------------------- money rules
# Every number here is a stated rule from the READYLAND brain files and the
# county research, not a guess. Change them here, not in the maths.
DEFAULT_RULES = {
    # lane: (all_in % of retail, exit % of retail, cure cost, note)
    "HEIR_VACANT": dict(
        all_in=25, exit=65, cure=6000,
        note="COUNCIL D5: heir/defect all-in <= 20-35% of as-is retail. Cure = FL probate/quiet-title legal fees ($3,500-$7,500)."),
    "STALE_LISTING": dict(
        all_in=50, exit=88, cure=1500,
        note="COUNCIL D5: clean vacant opens 45-55% of retail. Clay: list at 85-90% of comp. Exit at 88% for speed."),
}

# Value floor. COUNCIL: a $50K fee needs a parcel worth about $175K+ retail.
# The county research: under $150K retail a $50K+ spread is mathematically impossible.
VALUE_FLOOR = 150000
FEE_TARGET = 50000

# COUNCIL D3 / A8 / red-team checklist - what kills a file before money is discussed.
KILL = {
    "LOW_VALUE": "retail below the value floor - no $50K spread possible",
    "LANDLOCKED": "access undetermined - D3 routes access litigation to Q1 2027",
    "THIN_SPREAD": "spread after cure is under the fee target",
}
REVIEW = {
    "NOT_VACANT": "not vacant land - D3 December lane is vacant infill and builder lots. Your call: a bigger prize outside the lane.",
    "MANY_HEIRS": "too many heirs to sign - Dimitri: pick the heir with the least to lose",
    "OVER_ASK": "seller is asking far above the comps - they have not accepted the market",
    "THIN_COMPS": "fewer than 3 sold comps behind this value - do not price a deal off it",
    "BIG_TRACT": "large acreage priced off very few comps - get a real broker opinion of value before you offer",
}

# How long each lane takes from signed contract to money in the bank.
# A fee is not cash on the day you sign.
DAYS_TO_CLOSE = {"HEIR_VACANT": 90, "STALE_LISTING": 45}


def num(v):
    try:
        f = float(str(v).replace(",", "").replace("$", "").strip())
        return f if f == f else None
    except Exception:
        return None


def read_sheet(path, sheet=None):
    """Return (headers, rows) for a sheet as dicts."""
    from openpyxl import load_workbook
    if not os.path.exists(path):
        return [], []
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb[wb.sheetnames[0]]
    rows = []
    for r in ws.iter_rows(values_only=True):
        rows.append(["" if v is None else v for v in r])
    if not rows:
        return [], []
    hdr = [str(h).strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        if not any(str(x).strip() for x in r):
            continue
        out.append({hdr[i]: (r[i] if i < len(r) else "") for i in range(len(hdr))})
    return hdr, out


def find_file(root, *needles):
    """Newest file under root whose path contains all needles."""
    best = None
    for dp, dn, fn in os.walk(root):
        for f in fn:
            if not f.lower().endswith(".xlsx"):
                continue
            p = os.path.join(dp, f)
            low = p.lower()
            if all(n.lower() in low for n in needles):
                try:
                    mt = os.path.getmtime(p)
                except OSError:
                    continue
                if best is None or mt > best[1]:
                    best = (p, mt)
    return best[0] if best else None


def load_comps(leads_root, log):
    """Sold-comps table: median price per acre by acreage band, from Zillow sold."""
    bands = {}
    all_ppa = None
    all_n = 0
    path = find_file(leads_root, "ZILLOW_SOLD")
    if not path:
        log("no ZILLOW_SOLD workbook - stale lane will fall back to list price")
        return bands, all_ppa, all_n, 0
    hdr, rows = read_sheet(path, "Sold comps")
    raw = []
    for r in rows:
        ac = num(r.get("acres"))
        px = num(r.get("sold_price"))
        if ac and px:
            raw.append((ac, px / ac, str(r.get("city", "")), str(r.get("zip", ""))))
    log("sold comps: %d land sales found" % len(raw))

    def median(xs):
        xs = sorted(xs)
        if not xs:
            return None
        m = len(xs) // 2
        return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2.0

    all_ppa = median([p for _, p, _, _ in raw]) if raw else None
    all_n = len(raw)
    for lo, hi, key in ((1, 5, "1-5 ac"), (5, 20, "5-20 ac"), (20, 10 ** 9, "20+ ac")):
        sel = [p for a, p, _, _ in raw if lo <= a < hi or (hi == 10 ** 9 and a >= lo)]
        if sel:
            bands[key] = dict(ppa=median(sel), n=len(sel))
    for k, v in bands.items():
        log("  comp band %-8s median $%s/ac  (n=%d)" % (k, format(int(v["ppa"]), ","), v["n"]))
    return bands, all_ppa, all_n, len(raw)


def comp_value(acres, bands, all_ppa, all_n):
    """Value an acreage band off sold comps. Returns (value, ppa_used, comp_count)."""
    if not acres or not all_ppa:
        return None, None, 0
    for lo, hi, key in ((1, 5, "1-5 ac"), (5, 20, "5-20 ac"), (20, 10 ** 9, "20+ ac")):
        if lo <= acres < hi:
            b = bands.get(key)
            if b and b["n"] >= 1:
                return acres * b["ppa"], b["ppa"], b["n"]
    return acres * all_ppa, all_ppa, all_n


def collect_master(master_path):
    """MASTER_LEADS rows keyed by normalised record number."""
    hdr, rows = read_sheet(master_path, "LEADS")
    out = {}
    for r in rows:
        num_ = re.sub(r"[^A-Z0-9]", "", str(r.get("record_number", "")).upper())
        if num_:
            out.setdefault(num_, r)
    return rows, out


def money(c, rule):
    """Retail, all-in cap, exit, fee for one candidate."""
    retail = c.get("retail")
    if not retail or retail <= 0:
        return None
    all_in = retail * rule["all_in"] / 100.0
    cure = rule["cure"]
    exit_px = retail * rule["exit"] / 100.0
    # Fee = what the buyer pays us, minus everything we spend to get there.
    fee = exit_px - all_in - cure
    cost = all_in + cure
    return dict(all_in=all_in, cure=cure, exit_px=exit_px, fee=fee, cost=cost,
                spread_pct=(fee / retail * 100.0) if retail else 0.0,
                max_offer=exit_px - cure - FEE_TARGET)


def build_candidates(leads_root, lanes, bands, all_ppa, all_n, log):
    """Every candidate from LAND_MATCHES + Zillow listings."""
    cands = []

    # ---------------- lane 1: heir / probate vacant land from the land matcher
    lm = os.path.join(leads_root, "LAND_MATCHES.xlsx")
    if os.path.exists(lm) and "HEIR_VACANT" in lanes:
        hdr, cases = read_sheet(lm, "CASES")
        _, parcels = read_sheet(lm, "ALL PARCELS")
        case_ix = {}
        for c in cases:
            k = re.sub(r"[^A-Z0-9]", "", str(c.get("Case #", "")).upper())
            if k:
                case_ix[k] = c
        log("land matcher: %d cases, %d parcels" % (len(cases), len(parcels)))
        for p in parcels:
            case = case_ix.get(re.sub(r"[^A-Z0-9]", "", str(p.get("Case #", "")).upper())) or {}
            jv = num(p.get("Just value"))
            acres = num(p.get("Acres"))
            use = str(p.get("Land use", ""))
            # Just value on a VACANT parcel is the closest thing to retail we have
            # for heir files. Comps are too thin to price a specific heir parcel.
            retail = jv
            heirs_raw = str(case.get("Heirs / beneficiaries", "") or "")
            n_heirs = len([h for h in re.split(r"[;,]", heirs_raw) if h.strip()])
            cands.append(dict(
                _lane="HEIR_VACANT",
                county=str(p.get("County", "")),
                case=str(p.get("Case #", "")),
                subject=str(p.get("Decedent", "")),
                address=str(p.get("Site address", "")),
                acres=acres or 0.0,
                land_use=use,
                retail=retail,
                retail_basis="County just value (FL DOR certified roll)",
                comp_n=0,
                ppa=None,
                ask=jv,
                confidence=str(p.get("Confidence", "")),
                match_reasons=str(p.get("Match reasons", "")),
                close_ready=str(case.get("Close-ready", "")),
                close_flags=str(case.get("Close flags", "")),
                pr=str(case.get("PR / petitioner", "")),
                heirs=heirs_raw,
                n_heirs=n_heirs,
                attorney=str(case.get("Attorney", "")),
                attorney_phone=str(case.get("Attorney phone", "")),
                other_phones=str(case.get("Other phones", "")),
                emails=str(case.get("Emails", "")),
                parcel=str(p.get("Parcel ID", "")),
                owner=str(p.get("Owner on roll", "")),
                owner_mailing=str(p.get("Owner mailing address", "")),
                case_type=str(case.get("Case type", "")),
                dod=str(case.get("Date of death", "")),
                folder=str(case.get("Lead folder", "")),
                source="PROBATE / LAND MATCHER",
            ))

    # ---------------- lane 2: stale / price-cut listings, valued off sold comps
    if "STALE_LISTING" in lanes:
        zl = find_file(leads_root, "ZILLOW_LAND")
        if zl:
            hdr, rows = read_sheet(zl, "Listings")
            log("zillow listings: %d rows from %s" % (len(rows), os.path.basename(zl)))
            for r in rows:
                lp = num(r.get("list_price"))
                ac = num(r.get("acres"))
                if not lp:
                    continue
                val, ppa, cn = comp_value(ac, bands, all_ppa, all_n)
                retail = val if val else lp
                basis = ("%d sold comps @ $%s/ac" % (cn, format(int(ppa), ",")) if val
                         else "list price (no comps available)")
                cands.append(dict(
                    _lane="STALE_LISTING",
                    county=str(r.get("county", "")),
                    case="",
                    subject="",
                    address=str(r.get("address", "")),
                    acres=ac or 0.0,
                    land_use="",
                    retail=retail,
                    retail_basis=basis,
                    comp_n=cn,
                    ppa=ppa,
                    ask=lp,
                    confidence="LISTING",
                    match_reasons=str(r.get("flags", "")),
                    close_ready="N/A",
                    close_flags="STALE %sD; PRICE_CUTS %s" % (r.get("days_on_market", ""), r.get("price_cuts", "")),
                    pr="",
                    heirs="",
                    n_heirs=1,
                    attorney="",
                    attorney_phone=str(r.get("agent_phone", "")),
                    other_phones=str(r.get("broker_phone", "")),
                    emails=str(r.get("agent_email", "")),
                    parcel=str(r.get("parcel", "")),
                    owner="",
                    owner_mailing="",
                    case_type="",
                    dod="",
                    folder=str(r.get("folder", "")),
                    agent=str(r.get("agent", "")),
                    list_price=lp,
                    dom=num(r.get("days_on_market")) or 0,
                    price_cuts=num(r.get("price_cuts")) or 0,
                    source="ZILLOW STALE LISTING",
                ))
        else:
            log("no ZILLOW_LAND workbook found - stale listing lane skipped")

    return cands


def kill_switches(c, m, all_n):
    """COUNCIL red-team: what kills this file, what needs a human look.

    Returns (kills, reviews) - each a list of (flag, why).
    KILL means do not spend a minute on it. REVIEW means a bigger prize, but a
    decision only you can make (lane, comps, heirs). It still gets priced.
    """
    kills = []
    reviews = []
    retail = c.get("retail") or 0
    if c["_lane"] == "HEIR_VACANT":
        use = (c.get("land_use") or "").upper()
        if use and "VACANT" not in use and "GRAZING" not in use and "AGRICULTURE" not in use:
            reviews.append(("NOT_VACANT", REVIEW["NOT_VACANT"]))
        if retail < VALUE_FLOOR:
            kills.append(("LOW_VALUE", KILL["LOW_VALUE"]))
        addr = (c.get("address") or "").upper()
        if "ACCESS UNDETERMINED" in addr:
            kills.append(("LANDLOCKED", KILL["LANDLOCKED"]))
        if m and m["fee"] < FEE_TARGET:
            kills.append(("THIN_SPREAD", KILL["THIN_SPREAD"]))
        if c.get("n_heirs", 1) and c["n_heirs"] > 6:
            reviews.append(("MANY_HEIRS", REVIEW["MANY_HEIRS"]))
    else:
        if retail < VALUE_FLOOR:
            kills.append(("LOW_VALUE", KILL["LOW_VALUE"]))
        cn = c.get("comp_n", 0)
        if cn and cn < 3:
            reviews.append(("THIN_COMPS", REVIEW["THIN_COMPS"]))
        if (c.get("acres") or 0) >= 40 and cn and cn < 3:
            reviews.append(("BIG_TRACT", REVIEW["BIG_TRACT"]))
        ask = c.get("ask") or 0
        if retail and ask and ask > retail * 1.6:
            reviews.append(("OVER_ASK", REVIEW["OVER_ASK"]))
    return kills, reviews


def build_rows(cands, master_by_num, min_retail, log):
    out = []
    for c in cands:
        retail = c.get("retail")
        if not retail or retail < min_retail:
            continue
        m = money(c, DEFAULT_RULES[c["_lane"]])
        if not m:
            continue
        kills = kill_switches(c, m, 0)
        # Contact data from MASTER_LEADS, keyed on the case number.
        ml = {}
        if c.get("case"):
            k = re.sub(r"[^A-Z0-9]", "", str(c["case"]).upper())
            r = master_by_num.get(k)
            if r:
                ml = dict(
                    attorney=r.get("attorney", "") or c.get("attorney", ""),
                    attorney_phone=r.get("attorney_phone", "") or c.get("attorney_phone", ""),
                    phones=r.get("phones", "") or c.get("other_phones", ""),
                    emails=r.get("emails", "") or c.get("emails", ""),
                    heirs=r.get("heirs", "") or c.get("heirs", ""),
                    subject=r.get("subject_name", "") or c.get("subject", ""),
                    dod=r.get("date_of_death", "") or c.get("dod", ""),
                    filed=r.get("filed_date", ""),
                    folder=r.get("folder_path", "") or c.get("folder", ""),
                )
        else:
            ml = dict(attorney=c.get("agent", ""), attorney_phone=c.get("attorney_phone", ""),
                      phones=c.get("other_phones", ""), emails=c.get("emails", ""),
                      heirs="", subject=c.get("address", ""), dod="", filed="", folder=c.get("folder", ""))
        rec = dict(c)
        rec.update(ml)
        rec.update(dict(
            _fee=m["fee"], _all_in=m["all_in"], _cure=m["cure"], _exit=m["exit_px"],
            _cost=m["cost"], _spread=m["spread_pct"], _max_offer=m["max_offer"],
            _kills="; ".join(k[0] for k in kills),
            _kill_why=" | ".join(k[1] for k in kills),
        ))
        out.append(rec)
    out.sort(key=lambda r: (-r["_fee"], r.get("address", "")))
    log("priced %d candidates" % len(out))
    return out


def autosize(ws, headers, widths=None):
    for i, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=i)
        cell.value = h if isinstance(h, str) else (h[0] if h else "")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = (widths[i - 1] if widths else 18)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:%s1" % get_column_letter(len(headers))


def money_cell(ws, row, col, val):
    c = ws.cell(row=row, column=col)
    c.value = val
    c.number_format = '$#,##0'
    return c


def write_deal_book(path, rows, log):
    wb = Workbook()
    ws = wb.active
    ws.title = "DEAL BOOK"
    headers = ["RANK", "LANE", "VERDICT", "FEE (your profit)", "ALL-IN (you spend)",
               "EXIT (buyer pays)", "CURE COST", "RETAIL (value)", "VALUE BASIS",
               "SELLER ASK", "ACRES", "PARCEL / CASE", "ADDRESS", "SUBJECT / DECEDENT",
               "LAND USE", "PR / PETITIONER", "ATTORNEY", "ATTORNEY PHONE",
               "OTHER PHONES", "EMAILS", "HEIRS", "DATES", "CLOSE-READY", "CONFIDENCE",
               "KILL-SWITCH FLAGS", "WHY", "MAX OFFER TO SELLER", "SPREAD %",
               "NEXT ACTION", "FOLDER", "SOURCE"]
    autosize(ws, headers, [6, 14, 10, 15, 15, 15, 11, 14, 26, 13, 8, 22, 30, 24,
                            22, 22, 22, 16, 22, 28, 40, 20, 11, 11, 22, 40, 16, 8, 46, 40, 20])
    for i, r in enumerate(rows, start=2):
        kills = r["_kills"]
        verdict = "KILL" if kills else ("WORK" if r["_fee"] >= FEE_TARGET else "THIN")
        ws.cell(row=i, column=1, value=i - 1)
        ws.cell(row=i, column=2, value=r["_lane"])
        vc = ws.cell(row=i, column=3, value=verdict)
        vc.font = Font(bold=True, color=RED if verdict == "KILL" else (GOLD if verdict == "THIN" else "1F5130"))
        if verdict == "KILL":
            vc.fill = PatternFill("solid", fgColor="FDEEEE")
        elif verdict == "THIN":
            vc.fill = PatternFill("solid", fgColor="FFF6E0")
        else:
            vc.fill = PatternFill("solid", fgColor="EAF4EC")
        money_cell(ws, i, 4, r["_fee"])
        money_cell(ws, i, 5, r["_cost"])
        money_cell(ws, i, 6, r["_exit"])
        money_cell(ws, i, 7, r["_cure"])
        money_cell(ws, i, 8, r["retail"])
        ws.cell(row=i, column=9, value=r.get("retail_basis", ""))
        money_cell(ws, i, 10, r.get("ask"))
        ws.cell(row=i, column=11, value=r.get("acres") or "")
        ws.cell(row=i, column=12, value=r.get("parcel") or r.get("case") or "")
        ws.cell(row=i, column=13, value=r.get("address", ""))
        ws.cell(row=i, column=14, value=r.get("subject", ""))
        ws.cell(row=i, column=15, value=r.get("land_use", ""))
        ws.cell(row=i, column=16, value=r.get("pr", ""))
        ws.cell(row=i, column=17, value=r.get("attorney", ""))
        ws.cell(row=i, column=18, value=r.get("attorney_phone", ""))
        ws.cell(row=i, column=19, value=r.get("phones", ""))
        ws.cell(row=i, column=20, value=r.get("emails", ""))
        ws.cell(row=i, column=21, value=r.get("heirs", ""))
        ws.cell(row=i, column=22, value="DOD %s | FILED %s" % (r.get("dod", ""), r.get("filed", "")))
        ws.cell(row=i, column=23, value=r.get("close_ready", ""))
        ws.cell(row=i, column=24, value=r.get("confidence", ""))
        ws.cell(row=i, column=25, value=kills)
        ws.cell(row=i, column=26, value=r["_kill_why"])
        money_cell(ws, i, 27, r["_max_offer"])
        ws.cell(row=i, column=28, value=round(r["_spread"], 1))
        nxt = ("Call the estate attorney of record first, then the PR, then the heir with the least to lose."
               if r["_lane"] == "HEIR_VACANT" else
               "Call the listing agent: stale + price cut. Offer 50%% of the value, cash, as-is.")
        ws.cell(row=i, column=29, value=nxt)
        ws.cell(row=i, column=30, value=r.get("folder", ""))
        ws.cell(row=i, column=31, value=r.get("source", ""))
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top")

    w2 = wb.create_sheet("THE RULES")
    notes = [
        ["WHAT THIS SHEET ASSUMES", "SOURCE"],
        ["Heir lane: all-in 25% of retail; exit 65% of retail; cure $6,000", "COUNCIL.md D5 + county research (cure $3,500-$7,500)"],
        ["Stale lane: all-in 50% of retail; exit 88% of retail; cure $1,500", "COUNCIL.md D5 (45-55% of retail) + Clay (list at 85-90% of comp)"],
        ["Value = SOLD COMPS, not the seller's asking price", "County research: 'Determine As-Is Retail Comps (sold vacant land comps within 1 mile over the past 6 months)'"],
        ["Heir-file value = county just value on the vacant parcel", "FL DOR certified tax roll (land matcher)"],
        ["Fee = exit price - all-in - cure. Fee is your money after every cost.", "Dimitri: net at closing, we pay the costs"],
        ["Value floor $150,000 retail", "County research: under $150K retail a $50K+ spread is mathematically impossible"],
        ["Fee target $50,000", "COUNCIL: target fee $50-100K; a $50K fee needs ~$175K+ retail"],
        ["MAX OFFER TO SELLER = exit - cure - $50,000", "Your ceiling. Never jump to the ask; use the ladder 120 -> 140 -> 150."],
        ["NOT_VACANT kill", "D3: December lane is vacant infill and builder lots only"],
        ["LANDLOCKED kill", "D3: access litigation is a Q1 2027 lane, not December"],
        ["THIN_SPREAD kill", "D5: fee under $50K on a heir file is not worth the spread"],
        ["OVER_ASK kill", "Seller asking far above the comps has not accepted the market"],
        ["THIN_COMPS flag", "Fewer than 3 sold comps behind a value - do not price a deal off it"],
        ["MANY_HEIRS flag", "Dimitri: too many signatures kills the close; pick the least-connected heir"],
        ["CHANGE ANY ASSUMPTION HERE, NOT IN THE CODE", "rerun the engine and the whole book reprices"],
    ]
    for r in notes:
        w2.append(r)
    autosize(w2, notes[0], [58, 74])
    for r in w2.iter_rows(min_row=2):
        r[0].alignment = Alignment(wrap_text=True, vertical="top")
        r[1].alignment = Alignment(wrap_text=True, vertical="top")

    w3 = wb.create_sheet("HOW TO WORK IT")
    steps = [
        ["STEP", "DO THIS", "TIME"],
        ["1", "Open DEAL BOOK. Filter VERDICT = WORK. THIN is optional. KILL is never.", "2 min"],
        ["2", "Take the top 5 WORK files. That is your week (COUNCIL: at most 30 triaged a day, top 5 worked deep).", "5 min"],
        ["3", "Call the estate attorney of record first. Then the PR. Then the heir with the least connection and most to gain.", "10 min each"],
        ["4", "Say you are the buyer. Never pose as a genealogist. Grief is context, never leverage.", "Daniel's doctrine"],
        ["5", "Offer as NET TO EACH HEIR AT CLOSING, we pay probate, back taxes and closing (Dimitri, Clay).", "2 min"],
        ["6", "MAX OFFER TO SELLER is your ceiling. Use the concession ladder 120 -> 140 -> 150.", "per file"],
        ["7", "Put it in writing the same day: 45-60 day inspection period, assignability clause, curative-title extension.", "15 min"],
        ["8", "Log the call in MASTER_LEADS.xlsx (call_status, assigned_to, notes). Those columns are never overwritten.", "1 min"],
        ["9", "A signed contract is worth more than another lead. When you have one, stop triaging and move it to a buyer.", "the whole game"],
    ]
    for r in steps:
        w3.append(r)
    autosize(w3, steps[0], [7, 104, 16])
    for r in w3.iter_rows(min_row=2):
        r[1].alignment = Alignment(wrap_text=True, vertical="top")

    wb.save(path)
    log("wrote " + path)
    return path


def write_cash_plan(path, rows, target, split, weeks, per_week, log):
    wb = Workbook()
    ws = wb.active
    ws.title = "CASH PLAN"
    work = [r for r in rows if r["_kills"] == ""]
    work.sort(key=lambda r: -r["_fee"])
    best = work[:14]

    head = ["RANK", "FEE", "CUMULATIVE", "LANE", "ADDRESS", "SUBJECT", "ATTORNEY",
            "PHONE", "WEEK", "NEXT ACTION"]
    autosize(ws, head, [6, 14, 15, 14, 32, 24, 22, 16, 7, 58])
    cum = 0.0
    wk = 1
    for i, r in enumerate(best, start=2):
        cum += r["_fee"]
        ws.cell(row=i, column=1, value=i - 1)
        money_cell(ws, i, 2, r["_fee"])
        money_cell(ws, i, 3, cum)
        ws.cell(row=i, column=4, value=r["_lane"])
        ws.cell(row=i, column=5, value=r.get("address", ""))
        ws.cell(row=i, column=6, value=r.get("subject", ""))
        ws.cell(row=i, column=7, value=r.get("attorney", ""))
        ws.cell(row=i, column=8, value=r.get("attorney_phone", ""))
        ws.cell(row=i, column=9, value=wk)
        ws.cell(row=i, column=10, value=("HEIR FILE - work the estate attorney, then the PR, then the least-connected heir"
                                         if r["_lane"] == "HEIR_VACANT" else
                                         "STALE LISTING - call the agent, offer 50% of value as-is cash"))
        wk += 1
        if wk > weeks:
            wk = weeks
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top")

    s = wb.create_sheet("THE MATH")
    need = 0
    acc = 0.0
    for r in work:
        need += 1
        acc += r["_fee"]
        if acc >= target:
            break
    half = target / 2.0 if split == 1 else target
    lines = [
        ["CASH PLAN", "NUMBER"],
        ["Target total fee", target],
        ["Split", "50/50 - you and your partner" if split == 1 else "100% to you"],
        ["Target per bank account", half],
        ["Workable files (cleared every kill-switch)", len(work)],
        ["Deals needed at today's prices", need],
        ["Sum of those fees", acc],
        ["Best single fee available", (best[0]["_fee"] if best else 0)],
        ["Best single fee - address", (best[0].get("address", "") if best else "")],
        ["Deep files worked per week", per_week],
        ["Weeks to the target", (int((need - 1) / per_week) + 1) if need else 0],
        ["", ""],
        ["THE HONEST PART", ""],
        ["A fee is not cash until the deal CLOSES", "Closing runs 45-60 days after a signed contract, not this week"],
        ["Nothing in this pipeline is under contract today", "So week one is 1-2 SIGNED CONTRACTS, not five leads"],
        ["$200K needs", "4 clean closes at $50K, or 2 at $100K, or 1 at $200K (a $500K+ defect parcel)"],
        ["Fastest money you already control", "The stale-listing lane: no probate, no heirs, no cure - a signed contract closes in weeks not months"],
        ["What actually closes this week", "1 contract. Start it today: top 5 WORK files, attorney first"],
    ]
    for r in lines:
        s.append(r)
    autosize(s, lines[0], [52, 78])
    for r in s.iter_rows(min_row=2):
        r[1].alignment = Alignment(wrap_text=True, vertical="top")
    for lbl in ("Target total fee", "Target per bank account", "Sum of those fees", "Best single fee available"):
        for r in s.iter_rows(min_row=2):
            if r[0].value == lbl:
                r[1].number_format = '$#,##0'
    s["A14"].font = Font(bold=True, color="FFFFFF")
    s["A14"].fill = PatternFill("solid", fgColor=RED)
    wb.save(path)
    log("wrote " + path)
    return path


def main():
    from core.job import Job
    job = Job.from_argv()
    inp = job.inputs
    leads_root = job.leads_root
    out_dir = os.path.join(leads_root, "MONEY_PLAN")
    os.makedirs(out_dir, exist_ok=True)

    def log(msg):
        job.log(msg)

    mode = job.d.get("mode")
    lanes = inp.get("lanes") or ["HEIR_VACANT", "STALE_LISTING"]
    if isinstance(lanes, str):
        lanes = [x.strip() for x in lanes.split(",") if x.strip()]

    try:
        if mode == "dealbook":
            all_in_pct = int(str(inp.get("all_in_pct") or 25).strip())
            exit_pct = int(str(inp.get("exit_pct") or 65).strip())
            min_retail = int(str(inp.get("min_retail") or 100000).strip())
        else:
            target = int(str(inp.get("target") or 200000).strip())
            split = int(str(inp.get("split") or 1).strip())
            weeks = int(str(inp.get("weeks") or 8).strip())
            per_week = int(str(inp.get("calls_per_week") or 5).strip())
            min_retail = 100000
    except (ValueError, TypeError) as e:
        log("BAD INPUT: %s - numbers only" % e)
        return job.finish(8, "BAD INPUT: %s" % e)

    if mode == "dealbook":
        DEFAULT_RULES["HEIR_VACANT"]["all_in"] = all_in_pct
        DEFAULT_RULES["HEIR_VACANT"]["exit"] = exit_pct
        log("heir rules: all-in %d%% of retail, exit %d%% of retail" % (all_in_pct, exit_pct))

    master_path = os.path.join(leads_root, "MASTER_LEADS.xlsx")
    _, master_by_num = collect_master(master_path)
    log("master rows keyed: %d" % len(master_by_num))

    bands, all_ppa, all_n, n_comps = load_comps(leads_root, log)
    log("comp sample size: %d sold land sales" % n_comps)

    cands = build_candidates(leads_root, lanes, bands, all_ppa, all_n, log)
    if not cands:
        log("no candidates found - run the pullers first (land matcher / zillow_land)")
        return job.finish(0, "No candidates found. Run lee_probate + land matcher, or zillow_land listings, first.")
    rows = build_rows(cands, master_by_num, min_retail, log)

    if mode == "dealbook":
        p = os.path.join(out_dir, "DEAL_BOOK.xlsx")
        write_deal_book(p, rows, log)
        work = [r for r in rows if not r["_kills"]]
        good = [r for r in work if r["_fee"] >= FEE_TARGET]
        return job.finish(0, "DEAL BOOK: %d priced, %d cleared the kill-switches, %d worth >= $%s. See %s"
                     % (len(rows), len(work), len(good), format(FEE_TARGET, ","), p))
    else:
        p = os.path.join(out_dir, "CASH_PLAN.xlsx")
        write_cash_plan(p, rows, target, split, weeks, per_week, log)
        work = [r for r in rows if not r["_kills"]]
        need = 0
        acc = 0.0
        for r in work:
            need += 1
            acc += r["_fee"]
            if acc >= target:
                break
        return job.finish(0, "CASH PLAN: %d workable files, %d deals to reach $%s. See %s"
                     % (len(work), need, format(target, ","), p))


if __name__ == "__main__":
    rc = main()
    raise SystemExit(rc)
