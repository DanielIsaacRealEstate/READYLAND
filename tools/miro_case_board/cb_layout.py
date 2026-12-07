# -*- coding: utf-8 -*-
"""Lead dict -> case-board SPEC (pure data, no network).

The same spec feeds (a) the Miro REST builder, (b) an SVG preview you can open
in any browser, (c) the dry-run / tests.

Layout (all numbers are frame-relative, top-left origin):
   LEFT   x=60    w=1000   subject/parcel, red-flag checklist, offer/deal box
   MIDDLE x=1120  w=1560   heir tree, chain-of-title timeline, contacts
   DOCS   x=2740  w=900    pinned document cards (2 per row) wired to people
   LIENS  x=3700  w=740    liens and encumbrances column
"""
import hashlib, html, math, re
from datetime import datetime
from cb_model import rel_kind, doc_label
from cb_common import norm_key

# ---- Bright Paper pigments (faint / light / medium / dark) ----
INK, BODY, LINE, GREY_F, WHITE = "#1a1a1a", "#595959", "#b0b0b0", "#f7f7f7", "#ffffff"
BLUE_F, BLUE_L, BLUE_M, BLUE_D = "#f0f5fd", "#c6dcff", "#659df2", "#305bab"
GREEN_F, GREEN_L, GREEN_M, GREEN_D = "#eaf9ef", "#adf0c7", "#2dc75c", "#067429"
YEL_F, YEL_L, YEL_M, YEL_D = "#fffbed", "#fff6b6", "#ffdc4a", "#af7e04"
RED_F, RED_L, RED_M, RED_D = "#fff0f0", "#ffc6c6", "#ff6464", "#bd0a0a"
ORG_L, ORG_M = "#f8d3af", "#fe9f4d"
PUR_L, PUR_M = "#dedaff", "#8f7fee"

FRAME_W = 4500
LEFT_X, LEFT_W = 60, 1000
MID_X, MID_W = 1120, 1560
DOC_X, DOC_W = 2740, 900
LIEN_X, LIEN_W = 3700, 740
TOP = 260
GAP_SECTION = 110

STATUS_PERSON = {
    "SIGNED": (GREEN_L, GREEN_M),
    "UNSIGNED": (YEL_L, YEL_M),
    "MISSING": (RED_L, RED_M),
    "DECEASED": (GREY_F, LINE),
    "PREDECEASED": (GREY_F, LINE),
}
STATUS_FLAG = {"CLEAR": (GREEN_L, GREEN_M), "CHECK": (YEL_L, YEL_M), "FLAG": (RED_L, RED_M)}
STATUS_RE = re.compile(r"STATUS:\s*([A-Z]+)")


def clip(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "\u2026"


def md_to_html(lines):
    """'**bold**' and '[[url|label]]' -> Miro-safe html (<p> per line)."""
    out = []
    for ln in lines:
        e = html.escape(ln, quote=False)
        e = re.sub(r"\[\[(https?://[^|\]]+)\|([^\]]+)\]\]", lambda m: '<a href="%s">%s</a>' % (m.group(1), m.group(2)), e)
        e = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", e)
        out.append("<p>%s</p>" % (e if e else "&nbsp;"))
    return "".join(out)


def plain(htm):
    t = re.sub(r"</p>\s*<p>|<br\s*/?>", "\n", htm or "")
    t = re.sub(r"<[^>]+>", "", t)
    return html.unescape(t).replace("\xa0", " ")


def norm_text(htm):
    return re.sub(r"\s+", " ", plain(htm)).strip().lower()


def short_hash(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]


def parse_status(text, kind):
    m = STATUS_RE.search(plain(text).upper())
    if not m:
        return None
    s = m.group(1)
    table = STATUS_PERSON if kind == "person" else STATUS_FLAG
    return s if s in table else None


def style_for(kind, status):
    table = STATUS_PERSON if kind == "person" else STATUS_FLAG
    return table.get(status)


class Spec:
    def __init__(self, title):
        self.title = title
        self.items, self.conns = [], []
        self.w, self.h = FRAME_W, 3000
        self._keys = set()

    def add(self, key, x, y, w, h, lines, fs=22, fill=WHITE, border=LINE, bw=2, shape="rectangle",
            kind="shape", align="left", valign="top", color=INK, status_kind=None, status=None, ref=None):
        base, n = key, 2
        while key in self._keys:
            key = "%s#%d" % (base, n); n += 1
        self._keys.add(key)
        it = {"key": key, "kind": kind, "shape": shape, "x": x, "y": y, "w": w, "h": h, "fs": fs, "fill": fill,
              "border": border, "bw": bw, "align": align, "valign": valign, "color": color,
              "html": md_to_html(lines), "status_kind": status_kind, "status": status, "ref": ref or key}
        it["spec_hash"] = short_hash(it["html"])
        self.items.append(it)
        return it

    def conn(self, key, a, b, sa=None, sb=None, color=BLUE_M, w=2, dash=False, arrow="none", shape="curved", label=""):
        self.conns.append({"key": key, "a": a, "b": b, "sa": sa, "sb": sb, "color": color, "w": w, "dash": dash,
                           "arrow": arrow, "shape": shape, "label": label})

    def item(self, key):
        for it in self.items:
            if it["key"] == key:
                return it


def label(sp, key, x, y, w, h, lines, fs=40, color=INK, align="left", valign="middle"):
    return sp.add(key, x, y, w, h, lines, fs=fs, fill=None, border=None, bw=0, kind="label", align=align,
                  valign=valign, color=color)


def section_header(sp, key, x, y, w, text, sub=""):
    label(sp, key, x, y, w, 64, ["**%s**" % text], fs=34)
    if sub:
        label(sp, key + ".sub", x, y + 58, w, 40, [sub], fs=20, color=BODY)
        return y + 108
    return y + 84


# ---------------------------------------------------------------- date helper
def parse_date(s):
    s = (s or "").strip()
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(s, fmt)
        except Exception:
            pass
    return None


def q(v, fallback="??"):
    v = (v or "").strip()
    return v if v and v.lower() not in ("none", "-") else fallback


# ---------------------------------------------------------------- doc routing
DOC_TARGET = [
    (r"DEATH|CERTIFICATE OF DEATH", "decedent"),
    (r"WILL|CODICIL|TRUST", "decedent"),
    (r"HOMESTEAD", "decedent"),
    (r"LETTERS|PETITION|OATH|BOND|INVENTORY|CHECKLIST|AFFIDAVIT|NOTICE|ORDER|PROOF|DESIGNATION|APPLICATION", "pr"),
    (r"WAIVER|CONSENT|JOINDER|RELEASE|DEED|QUIT|DISCLAIMER", "heir"),
]


def doc_target(doc):
    t = (doc.get("type") or "").upper().replace("_", " ")
    for rx, tgt in DOC_TARGET:
        if re.search(rx, t):
            return tgt
    return "decedent"


# ---------------------------------------------------------------- the build
def build_spec(L):
    subj = L.get("subject") or "UNKNOWN SUBJECT"
    case = L.get("case_no") or ""
    cs = " ".join(x for x in (L.get("county", ""), L.get("source", "")) if x).strip()
    title = "CASE \u00b7 %s \u00b7 %s%s" % (subj.upper(), case or "no case #", (" \u00b7 " + cs) if cs else "")
    sp = Spec(clip(title, 120))
    ov = L.get("overrides") or {}

    # ------------------------------------------------------------ header
    label(sp, "title", 60, 40, 2900, 90, ["**%s**" % clip(subj.upper(), 60)], fs=64)
    bits = [x for x in (cs.title(), "Case %s" % case if case else "", L.get("record_type", ""),
                        ("Filed " + L["filed"]) if L.get("filed") else "", ("Status " + L["status"]) if L.get("status") else "",
                        "%d documents" % len(L.get("docs", []))) if x]
    label(sp, "subtitle", 60, 135, 3300, 50, [" \u00b7 ".join(bits)], fs=26, color=BODY)
    fl = [f for f in L.get("flags", []) if f]
    if fl:
        label(sp, "flags", 60, 185, 3300, 44, ["Flags: " + clip("; ".join(fl), 200)], fs=22, color=RED_D)
    label(sp, "built", 3340, 60, 1100, 40, ["Edit any card in Miro - re-running never overwrites a card you changed."],
          fs=18, color=BODY, align="right")

    cols_y = {"left": TOP, "mid": TOP, "doc": TOP, "lien": TOP}

    # ============================================================ LEFT: subject / parcel
    y = section_header(sp, "h.subject", LEFT_X, cols_y["left"], LEFT_W, "SUBJECT \u00b7 PARCEL")
    prop = L.get("property") or []
    parcel = q(ov.get("parcel_id") or ((ov.get("parcel") or {}).get("id")), "")
    if not parcel:
        for p in prop:
            m = re.search(r"\b(\d{1,2}[-\s]\d{2}[-\s]\d{2}[-\s]\w{2}[-\s]\w{5}[-\s]\w{4}|\d{2}-\d{2}-\d{2}-[\w-]{6,25}|\d{10,26})\b", p)
            if m:
                parcel = m.group(1)
                break
    pv = ov.get("parcel") or {}
    prop_txt = clip("; ".join(prop), 150) if prop else ""
    sub_lines = [
        "**Decedent / owner:** %s" % clip(subj, 60),
        "**Date of death:** %s" % q(L.get("dod")),
        "**Parcel ID:** %s" % q(parcel or pv.get("id")),
        "**Address / situs:** %s" % q(pv.get("address") or (prop_txt if not parcel else "")),
        "**Last address:** %s" % q(clip(L.get("decedent_addr", ""), 80)),
        "**Acreage:** %s" % q(pv.get("acreage")),
        "**Just / assessed value:** %s" % q(pv.get("value")),
        "**Flood zone / wetlands:** %s" % q(pv.get("flood")),
        "**Access (road / easement):** %s" % q(pv.get("access")),
    ]
    if prop and parcel:
        sub_lines.append("Filings mention: " + clip("; ".join(prop), 140))
    if not prop and not parcel:
        sub_lines.append("No parcel in the filings - look up the owner on the property appraiser site.")
    if L.get("assets_text"):
        sub_lines.append("Assets listed: " + clip(L["assets_text"], 160))
    h = 120 + 38 * len(sub_lines)
    sp.add("subject", LEFT_X, y, LEFT_W, h, sub_lines, fs=24, fill=BLUE_F, border=BLUE_M, bw=3, shape="round_rectangle")
    y += h + GAP_SECTION
    cols_y["left"] = y

    # ============================================================ LEFT: red-flag checklist
    docs = L.get("docs", [])
    dtypes = " ".join(d["type"].upper() for d in docs)
    flags_u = " ".join(L.get("flags", [])).upper()
    summary_admin = bool(re.search(r"SUMMARY", (L.get("record_type", "") + flags_u).upper()))
    has_letters = "LETTERS" in dtypes
    has_order = "ORDER" in dtypes
    homestead = ("HOMESTEAD" in dtypes) or ("HOMESTEAD" in flags_u)
    lien_docs = [d for d in docs if re.search(r"LIEN|LIS PENDENS|MORTGAGE|JUDGMENT|CLAIM", d["type"].upper().replace("_", " "))]
    if summary_admin:
        auth = ("CHECK", "Summary administration: no personal rep - every heir/beneficiary must sign. Confirm who inherits.")
    elif has_letters:
        auth = ("CHECK", "Letters of Administration in folder - confirm PR is active and may sell (or needs court approval).")
    elif has_order:
        auth = ("CHECK", "Order in folder but no Letters - confirm a PR was appointed and has authority to sell.")
    else:
        auth = ("FLAG", "No Letters / order in folder - who has authority to sign? Check the docket.")
    flags_def = [
        ("authority", "AUTHORITY \u2013 who can sign?", auth),
        ("homestead", "HOMESTEAD",
         ("FLAG", "Homestead mentioned or petition filed - protected property; need court order or all heirs' joinders.") if homestead
         else ("CHECK", "Was it the decedent's homestead? Homestead cannot be devised freely - confirm before offering.")),
        ("medicaid", "MEDICAID ESTATE RECOVERY",
         ("CHECK", "Did the decedent receive Medicaid at 55+? AHCA may have a claim against the estate - request a claim check.")),
        ("liens", "LIENS ON TITLE",
         ("FLAG", "Lien-type documents in folder (%d) - get payoff amounts." % len(lien_docs)) if lien_docs
         else ("CHECK", "Run a name + parcel search in Official Records: mortgages, judgments, HOA, code, IRS.")),
        ("taxdeed", "TAX DEED DATE", ("CHECK", "Tax certificates or a tax deed application? Get the sale date from the tax collector.")),
        ("access", "ACCESS", ("CHECK", "Legal road access or recorded easement? Landlocked = value drops, or a curative play.")),
        ("flood", "ACREAGE \u00b7 FLOOD \u00b7 WETLANDS", ("CHECK", "Usable acres, flood zone, wetlands, buildable lot size.")),
        ("title", "TITLE COMPANY SIGN-OFF", ("CHECK", "Title company confirms it will insure and lists exactly what it needs signed.")),
    ]
    y = section_header(sp, "h.flags", LEFT_X, cols_y["left"], LEFT_W, "RED-FLAG CHECKLIST",
                       "Set the last line to STATUS: CLEAR, CHECK or FLAG - the colour follows.")
    for key, ttl, (st, txt) in flags_def:
        fill, border = STATUS_FLAG[st]
        sp.add("flag." + key, LEFT_X, y, LEFT_W, 178, ["**%s**" % ttl, clip(txt, 150), "**STATUS: %s**" % st], fs=24,
               fill=fill, border=border, bw=3, shape="round_rectangle", status_kind="flag", status=st)
        y += 198
    cols_y["left"] = y + GAP_SECTION - 20

    # ============================================================ LEFT: offer / deal box
    y = section_header(sp, "h.offer", LEFT_X, cols_y["left"], LEFT_W, "OFFER \u00b7 DEAL BOX")
    of = ov.get("offer") or {}
    heirs_all = L.get("heirs", [])
    split_names = [h["name"] for h in heirs_all if h.get("rel", "").lower().find("predecease") < 0][:8]
    offer = ["**Retail / ARV value:** %s" % q(of.get("retail")),
             "**Max offer (MAO):** %s" % q(of.get("max_offer")),
             "**Offer made / accepted:** %s" % q(of.get("offer")),
             "**Buyer:** %s" % q(of.get("buyer")),
             "**Buyer price / assignment fee:** %s" % q(of.get("buyer_price")),
             "**Title company / close date:** %s" % q(of.get("closing")),
             "", "**NET TO EACH HEIR**"]
    if split_names:
        for n in split_names:
            offer.append("  %s  =  $??  (share ??)" % clip(n, 34))
    else:
        offer.append("  (add heirs in the tree, then list each net here)")
    h = 80 + 38 * len(offer)
    sp.add("offer", LEFT_X, y, LEFT_W, h, offer, fs=24, fill=GREEN_F, border=GREEN_M, bw=3, shape="round_rectangle")
    cols_y["left"] = y + h

    # ============================================================ MIDDLE: heir tree
    y = section_header(sp, "h.tree", MID_X, cols_y["mid"], MID_W, "HEIRS \u00b7 FAMILY TREE",
                       "Colour = signature status. A red circle = missing signature.")
    y += 70   # room for a red circle above row 0
    CW, CH, CG, RG = 440, 270, 110, 125
    colx = [MID_X + i * (CW + CG) for i in range(3)]

    def person(key, kx, ky, name, role, phone, st, extra=""):
        fill, border = STATUS_PERSON[st]
        lines = ["**%s**" % clip(name, 30), clip(role, 46), "Phone: %s" % q(phone, "?? (skip trace)")]
        if extra:
            lines.append(clip(extra, 40))
        lines.append("**STATUS: %s**" % st)
        if st == "MISSING":
            cw, chh = CW * 1.3, CH * 1.5
            sp.add("circle." + key, kx + CW / 2 - cw / 2, ky + CH / 2 - chh / 2, cw, chh, [""], fill=None, border=RED_M, bw=9,
                   shape="circle", kind="circle", ref="circle." + key)
        return sp.add(key, kx, ky, CW, CH, lines, fs=24, fill=fill, border=border, bw=4, shape="round_rectangle",
                      status_kind="person", status=st, ref=key)

    people = {}
    # decedent (row 0, col 3)
    dod = L.get("dod", "")
    people["decedent"] = person("p.decedent", colx[2], y, subj, "DECEDENT \u00b7 date of death %s" % q(dod), "", "DECEASED",
                                clip(L.get("decedent_addr", ""), 50))
    # split heirs: spouse, pr, others
    hs = [dict(h) for h in heirs_all]
    pr_name = (L.get("petitioner") or "").split(";")[0].strip()
    spouse = next((h for h in hs if rel_kind(h.get("rel")) == "spouse"), None)
    if spouse:
        hs.remove(spouse)
    pr_heir = None
    if pr_name:
        pr_heir = next((h for h in hs if norm_key(h["name"]) == norm_key(pr_name)), None)
        if pr_heir:
            hs.remove(pr_heir)
    hs = [h for h in hs if rel_kind(h.get("rel")) != "pr" or norm_key(h["name"]) != norm_key(pr_name)]

    def hstatus(h, default="UNSIGNED"):
        s = (h.get("status") or "").upper()
        if rel_kind(h.get("rel")) == "predeceased":
            return "DECEASED"
        return s if s in STATUS_PERSON else default

    if spouse:
        people["spouse"] = person("p.spouse", colx[1], y, spouse["name"], "SPOUSE", spouse.get("phone"), hstatus(spouse),
                                  spouse.get("addr", ""))
    else:
        people["spouse"] = person("p.spouse", colx[1], y, "SPOUSE ??", "Surviving spouse? Confirm (married / widowed / predeceased)",
                                  "", "UNSIGNED")
    # legend (row 0, col 1)
    lg = [("SIGNED", GREEN_L, GREEN_M), ("UNSIGNED", YEL_L, YEL_M), ("MISSING + red circle", RED_L, RED_M), ("DECEASED", GREY_F, LINE)]
    for i, (t, f, b) in enumerate(lg):
        sp.add("legend.%d" % i, colx[0], y + 8 + i * 62, CW, 52, ["**%s**" % t], fs=22, fill=f, border=b, bw=3,
               shape="round_rectangle", align="center", valign="middle")
    row_y = y + CH + RG + 15

    # grid cells for row >= 1 ; cell (0, 2) is reserved for the personal representative
    cells = []
    for r in range(0, 40):
        for c in range(3):
            if r == 0 and c == 2:
                continue
            cells.append((r, c))
    ci = 0
    pr_node = None
    if pr_name or not summary_admin:
        if pr_heir:
            pr_node = person("p.pr", colx[2], row_y, pr_heir["name"],
                             "PERSONAL REP / PETITIONER + %s" % (pr_heir.get("rel") or "heir"), pr_heir.get("phone"), hstatus(pr_heir),
                             pr_heir.get("addr", ""))
        elif pr_name:
            pr_node = person("p.pr", colx[2], row_y, pr_name, "PERSONAL REP / PETITIONER (court-appointed)", "", "UNSIGNED",
                             L.get("petitioner_addr", ""))
        else:
            pr_node = person("p.pr", colx[2], row_y, "PERSONAL REP ??", "None named in the filings - check the docket", "", "UNSIGNED")
        people["pr"] = pr_node
    heir_nodes = []
    for i, h in enumerate(hs):
        r, c = cells[ci]; ci += 1
        n = person("p.heir%d" % (i + 1), colx[c], row_y + r * (CH + RG), h["name"], (h.get("rel") or "heir / beneficiary").upper(),
                   h.get("phone"), hstatus(h), h.get("addr", ""))
        n["_heir"] = h
        heir_nodes.append(n)
    ph = 2 if not hs else 1
    for j in range(ph):
        r, c = cells[ci]; ci += 1
        n = person("p.missing%d" % (j + 1), colx[c], row_y + r * (CH + RG), "HEIR ?? (add name)",
                   "Child / sibling / grandchild? Check the petition, will and obituary", "", "MISSING")
        heir_nodes.append(n)
    last_row = max([0] + [int(round((n["y"] - row_y) / (CH + RG))) for n in heir_nodes] + [0])
    tree_bottom = row_y + (last_row + 1) * (CH + RG) - RG + 70
    # tree connectors
    dec = people["decedent"]
    sp.conn("c.married", people["spouse"]["key"], dec["key"], sa="right", sb="left", color=BODY, w=3, shape="straight", label="married")
    if pr_node:
        sp.conn("c.pr", dec["key"], pr_node["key"], sa="bottom", sb="top", color=BODY, w=3, dash=True, arrow="end",
                shape="straight", label="appointed")
    by_name = {norm_key(n["_heir"]["name"]): n for n in heir_nodes if n.get("_heir")}
    above = {}
    for n in heir_nodes:
        above[(round(n["x"]), round(n["y"]))] = n
    for n in heir_nodes:
        h = n.get("_heir") or {}
        parent = by_name.get(norm_key(h.get("parent", ""))) if h.get("parent") else None
        row = int(round((n["y"] - row_y) / (CH + RG)))
        if parent:
            sp.conn("c.%s" % n["key"], parent["key"], n["key"], sa="bottom", sb="top", color=BODY, w=3, arrow="end", shape="elbowed")
        elif row == 0:
            sp.conn("c.%s" % n["key"], dec["key"], n["key"], sa="bottom", sb="top", color=BODY, w=3, arrow="end", shape="elbowed")
        else:
            up = above.get((round(n["x"]), round(n["y"] - (CH + RG))))
            if up is None and row == 1:
                up = None
            if up is not None:
                sp.conn("c.%s" % n["key"], up["key"], n["key"], sa="bottom", sb="top", color=LINE, w=2, dash=True, shape="straight",
                        label="also heir")
    for n in sp.items:
        n.pop("_heir", None)
    cols_y["mid"] = tree_bottom + GAP_SECTION - 40

    # ============================================================ MIDDLE: chain of title
    y = section_header(sp, "h.chain", MID_X, cols_y["mid"], MID_W, "CHAIN OF TITLE \u00b7 TIMELINE",
                       "Deeds, probate filings, liens, lis pendens, tax dates - oldest to newest.")
    ev = []
    order_doc = next((d for d in docs if "ORDER" in d["type"].upper() and "ADMITTING" in d["type"].upper()), None)
    letters_doc = next((d for d in docs if "LETTERS" in d["type"].upper()), None)
    hs_doc = next((d for d in docs if "HOMESTEAD" in d["type"].upper()), None)
    given = ov.get("timeline") or []
    given_types = {str(g.get("type", "")).lower() for g in given if isinstance(g, dict)}

    def E(typ, title, date, text, sortkey):
        ev.append({"type": typ, "title": title, "date": date, "text": text, "sort": sortkey})
    if "deed" not in given_types:
        E("DEED", "VESTING DEED INTO OWNER", "date ??", "Grantor ??  \u2192  grantee ??  (Official Records Bk/Pg ??)", (-2, 0))
    if "lien" not in given_types:
        E("LIEN", "MORTGAGES \u00b7 LIENS OF RECORD", "date ??", "Holder ??  amount ??  recorded ??", (-1, 0))
    d_dod = parse_date(dod)
    E("DEATH", "DATE OF DEATH", q(dod, "date ??"), "Order of death certificate: %s" % ("in folder" if "DEATH" in dtypes else "not in folder"),
      (0, d_dod.toordinal() if d_dod else 0))
    d_filed = parse_date(L.get("filed", ""))
    E("PROBATE", "PROBATE FILED", q(L.get("filed"), "date ??"), "%s  %s" % (case, L.get("record_type", "")),
      (0, d_filed.toordinal() if d_filed else 1))
    if hs_doc:
        E("PROBATE", "HOMESTEAD PETITION", "date ??", "Petition to determine homestead is in the folder (doc %02d)" % hs_doc["n"], (0, 2))
    if order_doc:
        E("PROBATE", "ORDER ADMITTING WILL", "date ??", "Doc %02d" % order_doc["n"], (0, 3))
    if letters_doc:
        E("PROBATE", "LETTERS OF ADMINISTRATION", "date ??", "Doc %02d" % letters_doc["n"], (0, 4))
    if "lis_pendens" not in given_types and "lis pendens" not in given_types:
        E("LIS PENDENS", "LIS PENDENS \u00b7 LAWSUITS?", "date ??", "Check the clerk's records for pending suits on the parcel", (1, 0))
    if "tax" not in given_types:
        E("TAX", "TAX CERTIFICATES \u00b7 TAX DEED", "sale date ??", "Delinquent years ??  certificate holder ??", (1, 1))
    for g in given:
        if isinstance(g, dict):
            gd = parse_date(str(g.get("date", "")))
            E(str(g.get("type", "OTHER")).upper().replace("_", " "), clip(g.get("title") or g.get("type", "EVENT"), 34).upper(),
              q(str(g.get("date", "")), "date ??"), clip(g.get("text", ""), 90), (0, gd.toordinal() if gd else 5))
    E("CLOSE", "TARGET \u00b7 ASSIGN / CLOSE", "date ??", "Our contract \u2192 buyer \u2192 title company", (2, 0))
    ev.sort(key=lambda e: e["sort"])
    chip_col = {"DEED": (BLUE_M, WHITE), "LIEN": (ORG_M, INK), "DEATH": (LINE, INK), "PROBATE": (PUR_M, WHITE),
                "LIS PENDENS": (RED_M, INK), "TAX": (YEL_M, INK), "CLOSE": (GREEN_M, INK)}
    NW, NH, NG = 340, 230, 66
    prev, tl_nodes = None, []
    for i, e in enumerate(ev):
        r, c = divmod(i, 4)
        nx, ny = MID_X + c * (NW + NG), y + 30 + r * (NH + 110)
        n = sp.add("tl.%d" % i, nx, ny, NW, NH, ["**%s**" % e["date"], "**%s**" % clip(e["title"], 30), clip(e["text"], 90)],
                   fs=22, fill=BLUE_F, border=BLUE_M, bw=3, shape="round_rectangle", ref="tl.%s" % e["type"].lower().replace(" ", "_") + "." + str(i))
        cf, ct = chip_col.get(e["type"], (LINE, INK))
        sp.add("tlchip.%d" % i, nx + 16, ny - 22, 190, 40, ["**%s**" % e["type"]], fs=18, fill=cf, border=cf, bw=2,
               shape="round_rectangle", align="center", valign="middle", color=ct)
        if prev is not None:
            same_row = (i % 4) != 0
            sp.conn("c.tl%d" % i, prev["key"], n["key"], sa="right" if same_row else "bottom", sb="left" if same_row else "top",
                    color=BODY, w=3, arrow="end", shape="straight" if same_row else "elbowed")
        prev = n
        tl_nodes.append(n)
    rows = int(math.ceil(len(ev) / 4.0))
    cols_y["mid"] = y + 30 + rows * (NH + 110) + GAP_SECTION - 60

    # ============================================================ MIDDLE: contacts
    contacts = []
    seen = set()
    def addc(name, role, phone, email, addr, src):
        k = (norm_key(name), norm_key(phone))
        if not (name or phone) or k in seen:
            return
        seen.add(k)
        contacts.append({"name": name or "(no name)", "role": role, "phone": phone, "email": email, "addr": addr, "src": src})
    for c in L.get("contacts", []):
        addc(c.get("name", ""), c.get("role", ""), c.get("phone", ""), c.get("email", ""), c.get("address", ""), c.get("source_doc", ""))
    if pr_name:
        addc(pr_name, "petitioner / PR", "", "", L.get("petitioner_addr", ""), "petition")
    if L.get("attorney"):
        addc(L["attorney"], "attorney", L.get("attorney_phone", ""), "", "", "case page")
    for h in heirs_all:
        addc(h["name"], h.get("rel") or "heir", h.get("phone", ""), "", h.get("addr", ""), "filings")
    for ph_ in L.get("phones", []):
        if not any(norm_key(ph_) == norm_key(c["phone"]) for c in contacts):
            addc("Phone found", "unattributed", ph_, "", "", "summary")
    if not contacts:
        addc("CONTACT ??", "none found in the folder", "", "", "", "skip trace needed")
    contacts = contacts[:24]
    y = section_header(sp, "h.contacts", MID_X, cols_y["mid"], MID_W, "CONTACTS (%d)" % len(contacts),
                       "From CONTACTS.csv and the lead summary - add anyone you reach.")
    KW, KH, KG = 490, 235, 45
    for i, c in enumerate(contacts):
        r, cc = divmod(i, 3)
        lines = ["**%s**" % clip(c["name"], 36), clip(c["role"], 50) or "role ??", "Phone: %s" % q(c["phone"], "?? (skip trace)")]
        if c["email"]:
            lines.append("Email: " + clip(c["email"], 38))
        elif c["addr"]:
            lines.append("Addr: " + clip(c["addr"], 42))
        lines.append("Source: " + (clip(c["src"], 36) or "??"))
        sp.add("contact.%d" % i, MID_X + cc * (KW + KG), y + r * (KH + 35), KW, KH, lines, fs=22, fill=BLUE_F, border=BLUE_L, bw=3,
               shape="round_rectangle")
    crow = int(math.ceil(len(contacts) / 3.0))
    cols_y["mid"] = y + crow * (KH + 35)

    # ============================================================ DOCS column
    y = section_header(sp, "h.docs", DOC_X, cols_y["doc"], DOC_W, "DOCUMENTS (%d)" % len(docs),
                       "Local file path on this PC - copy it into Explorer. Strings = which person it belongs to.")
    DW, DH, DG = 430, 250, 40
    doc_nodes = []
    for i, d in enumerate(docs):
        r, c = divmod(i, 2)
        lines = ["**%02d \u00b7 %s**" % (d["n"], clip(d["label"], 40)), "File: " + d["file"], "Path: " + clip(d["path"], 120)]
        if d.get("url", "").startswith("http"):
            lines.append("Portal: [[%s|open case page]]" % d["url"])
        n = sp.add("doc.%02d.%s" % (d["n"], norm_key(d["type"])[:24]), DOC_X + c * (DW + DG), y + r * (DH + 30), DW, DH, lines, fs=19,
                   fill=WHITE, border=BLUE_M, bw=3, shape="round_rectangle")
        doc_nodes.append((d, n))
    if not docs:
        sp.add("doc.none", DOC_X, y, DOC_W, 140, ["**No documents in this folder yet**", "Run the puller for this case, then re-run this tool."],
               fs=22, fill=GREY_F, border=LINE, bw=2, shape="round_rectangle")
    drow = int(math.ceil(len(docs) / 2.0)) if docs else 1
    cols_y["doc"] = y + drow * (DH + 30)

    heir_first = heir_nodes[0] if heir_nodes else dec
    for d, n in doc_nodes:
        t = doc_target(d)
        target = people.get("pr") if t == "pr" else (heir_first if t == "heir" else dec)
        target = target or dec
        sp.conn("c.doc.%s" % n["key"], target["key"], n["key"], sa="right", sb="left", color=BLUE_M, w=2, shape="curved")

    # ============================================================ LIENS column
    y = section_header(sp, "h.liens", LIEN_X, cols_y["lien"], LIEN_W, "LIENS \u00b7 ENCUMBRANCES",
                       "Every claim that must be paid or released at closing.")
    liens = []
    for g in ov.get("liens") or []:
        if isinstance(g, dict):
            liens.append((clip(g.get("type") or "LIEN", 36).upper(), g.get("holder"), g.get("amount"), g.get("recorded"),
                          (g.get("status") or "FLAG").upper()))
    if not liens:
        defaults = ["MORTGAGE(S)", "JUDGMENT \u00b7 HOA \u00b7 CODE LIENS", "IRS \u00b7 STATE TAX LIENS",
                    "MEDICAID ESTATE RECOVERY (AHCA)", "LIS PENDENS", "UNPAID TAXES \u00b7 TAX CERTIFICATES"]
        for t in defaults:
            liens.append((t, None, None, None, "CHECK"))
        for d in lien_docs:
            liens.append(("FROM DOC %02d: %s" % (d["n"], clip(d["label"], 22)), None, None, None, "FLAG"))
    for i, (t, holder, amt, rec, st) in enumerate(liens):
        st = st if st in STATUS_FLAG else "CHECK"
        fill, border = STATUS_FLAG[st]
        sp.add("lien.%d" % i, LIEN_X, y + i * 270, LIEN_W, 240,
               ["**%s**" % t, "Holder: %s" % q(holder), "Amount: %s" % q(amt, "$??"), "Recorded / Bk-Pg: %s" % q(rec), "**STATUS: %s**" % st],
               fs=23, fill=fill, border=border, bw=3, shape="round_rectangle", status_kind="flag", status=st)
    y += len(liens) * 270 + 10
    sp.add("lien.total", LIEN_X, y, LIEN_W, 150, ["**TOTAL TO PAY OFF (est.)**", "$??", "Subtract from the max offer before you talk to heirs."],
           fs=22, fill=GREY_F, border=LINE, bw=3, shape="round_rectangle")
    cols_y["lien"] = y + 150

    sp.h = int(max(cols_y.values()) + 120)
    return sp


# ---------------------------------------------------------------- SVG (preview + connector)
def _esc(s):
    return html.escape(s, quote=True)


def to_svg(sp, ox=0, oy=0, standalone=False, miro_dsl=True):
    """Spec -> SVG. miro_dsl=True writes the Canvas Composer dialect (frame <g>, data-content, data-start/end);
    miro_dsl=False writes plain SVG that any browser renders (preview)."""
    P = []
    if miro_dsl:
        P.append('<svg xmlns="http://www.w3.org/2000/svg">')
        P.append('<g id="frame" transform="translate(%d,%d)" data-frame="%s">' % (ox, oy, _esc(sp.title)))
        P.append('<rect data-type="frame" x="0" y="0" width="%d" height="%d" fill="#ffffff" data-title="%s" />' % (sp.w, sp.h, _esc(sp.title)))
    else:
        P.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="Open Sans, Arial, sans-serif">'
                 % (sp.w // 3, sp.h // 3, sp.w, sp.h))
        P.append('<rect x="0" y="0" width="%d" height="%d" fill="#ffffff" stroke="#b0b0b0" stroke-width="3"/>' % (sp.w, sp.h))
    ids = {}
    for it in sp.items:
        sid = "i%d" % (len(ids) + 1)
        ids[it["key"]] = sid
        x, y, w, h = [int(round(it[k])) for k in ("x", "y", "w", "h")]
        if it["kind"] == "circle":
            if miro_dsl:
                P.append('<ellipse id="%s" cx="%d" cy="%d" rx="%d" ry="%d" fill="none" stroke="%s" stroke-width="%d"/>'
                         % (sid, x + w // 2, y + h // 2, w // 2, h // 2, it["border"], it["bw"]))
            else:
                P.append('<ellipse cx="%d" cy="%d" rx="%d" ry="%d" fill="none" stroke="%s" stroke-width="%d"/>'
                         % (x + w // 2, y + h // 2, w // 2, h // 2, it["border"], it["bw"]))
            continue
        txt = it["html"]
        if it["kind"] == "label":
            body = re.sub(r"</p><p>", "<br/>", txt)
            body = re.sub(r"</?p>", "", body)
            body = re.sub(r"<(/?)strong>", r"<\1b>", body)
            if miro_dsl:
                P.append('<textArea id="%s" x="%d" y="%d" width="%d" font-size="%d" fill="%s" text-align="%s">%s</textArea>'
                         % (sid, x, y, w, it["fs"], it["color"], it["align"], body))
            else:
                lines = [l for l in plain(txt).split("\n")]
                tx = x if it["align"] == "left" else (x + w if it["align"] == "right" else x + w // 2)
                anc = {"left": "start", "right": "end", "center": "middle"}[it["align"]]
                bold = "<strong>" in txt
                for k, ln in enumerate(lines):
                    P.append('<text x="%d" y="%d" font-size="%d" fill="%s" text-anchor="%s" font-weight="%s">%s</text>'
                             % (tx, y + int(it["fs"] * 1.1) + k * int(it["fs"] * 1.3), it["fs"], it["color"], anc,
                                "700" if bold else "400", _esc(ln)))
            continue
        fill = it["fill"] or "none"
        rx = 14 if it["shape"] == "round_rectangle" else 0
        if miro_dsl:
            body = re.sub(r"</p><p>", "<br>", txt)
            body = re.sub(r"</?p>", "", body)
            body = re.sub(r"<(/?)strong>", r"<\1b>", body)
            body = re.sub(r"<a [^>]*>([^<]*)</a>", r"\1", body)
            P.append('<rect id="%s" x="%d" y="%d" width="%d" height="%d" rx="%d" fill="%s" stroke="%s" stroke-width="%d" '
                     'data-content="%s" data-text-align="%s" data-text-align-vertical="%s" data-font-size="%d" data-text-color="%s"/>'
                     % (sid, x, y, w, h, rx, fill, it["border"], it["bw"], _esc(body), it["align"], it["valign"], it["fs"], it["color"]))
        else:
            P.append('<rect x="%d" y="%d" width="%d" height="%d" rx="%d" fill="%s" stroke="%s" stroke-width="%d"/>'
                     % (x, y, w, h, rx, fill, it["border"], it["bw"]))
            lines = plain(txt).split("\n")
            bolds = re.findall(r"<p>(.*?)</p>", txt)
            lh = int(it["fs"] * 1.35)
            ty = y + 14 + it["fs"] if it["valign"] == "top" else y + h // 2 - (len(lines) * lh) // 2 + it["fs"]
            for k, ln in enumerate(lines):
                b = k < len(bolds) and "<strong>" in bolds[k]
                tx = x + 16 if it["align"] == "left" else x + w // 2
                anc = "start" if it["align"] == "left" else "middle"
                maxc = max(8, int((w - 28) / (it["fs"] * 0.56)))
                ln = ln if len(ln) <= maxc else ln[: maxc - 1] + "\u2026"
                P.append('<text x="%d" y="%d" font-size="%d" fill="%s" text-anchor="%s" font-weight="%s">%s</text>'
                         % (tx, ty + k * lh, it["fs"], it["color"], anc, "700" if b else "400", _esc(ln)))
    center = {it["key"]: (it["x"] + it["w"] / 2, it["y"] + it["h"] / 2, it["w"], it["h"]) for it in sp.items}
    for c in sp.conns:
        if c["a"] not in center or c["b"] not in center:
            continue
        ax, ay, aw, ah = center[c["a"]]
        bx, by, bw_, bh = center[c["b"]]
        def pt(cx, cy, w_, h_, side, ox_, oy_):
            if side == "right": return cx + w_ / 2, cy
            if side == "left": return cx - w_ / 2, cy
            if side == "top": return cx, cy - h_ / 2
            if side == "bottom": return cx, cy + h_ / 2
            dx, dy = ox_ - cx, oy_ - cy
            return (cx + (w_ / 2 if dx > 0 else -w_ / 2), cy) if abs(dx) * h_ > abs(dy) * w_ else (cx, cy + (h_ / 2 if dy > 0 else -h_ / 2))
        x1, y1 = pt(ax, ay, aw, ah, c["sa"], bx, by)
        x2, y2 = pt(bx, by, bw_, bh, c["sb"], ax, ay)
        if miro_dsl:
            P.append('<line id="k%s" x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="%d"%s%s data-start="%s" data-end="%s" data-shape="%s"%s%s%s />'
                     % (len(P), x1, y1, x2, y2, c["color"], c["w"], ' data-arrow="end"' if c["arrow"] == "end" else "",
                        ' stroke-dasharray="8,8"' if c["dash"] else "", ids[c["a"]], ids[c["b"]], c["shape"],
                        ' data-start-side="%s"' % c["sa"] if c["sa"] else "", ' data-end-side="%s"' % c["sb"] if c["sb"] else "",
                        ' data-content="%s"' % _esc(c["label"]) if c["label"] else ""))
        else:
            if c["shape"] == "elbowed":
                my = (y1 + y2) / 2
                P.append('<polyline points="%d,%d %d,%d %d,%d %d,%d" fill="none" stroke="%s" stroke-width="%d"%s/>'
                         % (x1, y1, x1, my, x2, my, x2, y2, c["color"], c["w"], ' stroke-dasharray="14,10"' if c["dash"] else ""))
            elif c["shape"] == "curved":
                mx = (x1 + x2) / 2
                P.append('<path d="M%d,%d C%d,%d %d,%d %d,%d" fill="none" stroke="%s" stroke-width="%d"/>'
                         % (x1, y1, mx, y1, mx, y2, x2, y2, c["color"], c["w"]))
            else:
                P.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="%d"%s/>'
                         % (x1, y1, x2, y2, c["color"], c["w"], ' stroke-dasharray="14,10"' if c["dash"] else ""))
            if c["label"]:
                P.append('<text x="%d" y="%d" font-size="20" fill="#595959" text-anchor="middle">%s</text>' % ((x1 + x2) / 2, (y1 + y2) / 2 - 8, _esc(c["label"])))
    if miro_dsl:
        P.append("</g>")
    P.append("</svg>")
    return "\n".join(P)
