"""Decedent name -> person variants; owner string -> match verdict.

A person variant = {first, firsts (with nicknames), middles [..], last [tokens], suffix}.
An owner string ("SMITH JOHN A & MARY B", "JOHN A SMITH TRUST", "SMITH JOHN A EST")
is split into owner segments; each segment is compared in LAST FIRST MIDDLE order
(how Florida rolls write people) and FIRST MIDDLE LAST order (trusts / estates).
"""
import re
import lm_core as C

SUFFIX = {"JR", "SR", "II", "III", "IV", "V", "2ND", "3RD"}
MARK_EST = {"EST", "ESTATE", "HEIRS", "HEIR", "DEC", "DECD", "DECEASED", "PR", "PERS", "REP", "UNKNOWN", "DEVISEES"}
MARK_TR = {"TR", "TRS", "TRUST", "TRUSTEE", "TRUSTEES", "REV", "REVOCABLE", "LIVING", "IRREVOCABLE", "FAMILY",
           "AGREEMENT", "DTD", "DATED", "UTD", "UAD", "DECL", "DECLARATION"}
MARK_LE = {"LIFE", "LE", "REM", "REMAINDER", "REMAINDERMAN"}
NOISE = {"OF", "THE", "FOR", "ET", "AL", "ETAL", "UX", "ETUX", "VIR", "ETVIR", "H/W", "HW", "JTWROS", "JT", "TEN", "TIC",
         "COM", "ENT", "C/O", "CO", "TRSTEE", "AS", "U/A", "UA", "L/E", "ESQ", "MD", "DR", "MRS", "MR", "MS", "AND",
         "WROS", "TBE", "TENANTS", "ENTIRETY", "SURV", "SURVIVORSHIP", "WITH", "RIGHTS", "IN", "BY", "THEIR"}
CORP = re.compile(r"\b(LLC|L L C|INC|CORP|CORPORATION|COMPANY|LTD|LP|LLLP|PARTNERS|PARTNERSHIP|HOLDINGS|PROPERTIES|"
                  r"INVESTMENTS?|DEVELOPMENT|HOMES|BUILDERS|BANK|ASSOCIATION|ASSN|HOA|CHURCH|COUNTY|CITY OF|STATE OF|"
                  r"DISTRICT|AUTHORITY|UTILIT|SCHOOL|FOUNDATION|REALTY|ENTERPRISES|GROUP|FUND|CAPITAL|VENTURES)\b")

NICK = {
    "WILLIAM": ["BILL", "WILL", "BILLY", "WM"], "ROBERT": ["BOB", "ROB", "BOBBY", "ROBT"], "RICHARD": ["DICK", "RICK", "RICH"],
    "JAMES": ["JIM", "JIMMY", "JAS"], "JOHN": ["JACK", "JON"], "MARGARET": ["PEGGY", "MAGGIE", "MARGIE"],
    "ELIZABETH": ["BETTY", "LIZ", "BETH", "ELIZ"], "CHARLES": ["CHUCK", "CHAS", "CHARLIE"], "THOMAS": ["TOM", "TOMMY", "THOS"],
    "JOSEPH": ["JOE", "JOS"], "EDWARD": ["ED", "EDDIE", "TED"], "PATRICIA": ["PAT", "PATTY", "TRISH"],
    "KATHERINE": ["KATHY", "KATE"], "CATHERINE": ["CATHY"], "MICHAEL": ["MIKE"],
    "DANIEL": ["DAN", "DANNY"], "ANTHONY": ["TONY"], "DONALD": ["DON"], "RONALD": ["RON"], "GERALD": ["JERRY"],
    "BARBARA": ["BARB"], "DOROTHY": ["DOT", "DOTTIE"], "SUSAN": ["SUE"], "DEBORAH": ["DEBBIE", "DEBRA"],
    "LAWRENCE": ["LARRY"], "STEPHEN": ["STEVE", "STEVEN"], "STEVEN": ["STEVE", "STEPHEN"], "FREDERICK": ["FRED"],
    "BENJAMIN": ["BEN"], "SAMUEL": ["SAM"], "ALEXANDER": ["ALEX"], "NICHOLAS": ["NICK"], "GREGORY": ["GREG"],
    "KENNETH": ["KEN"], "TIMOTHY": ["TIM"], "PATRICK": ["PAT"], "ALBERT": ["AL"], "ALFRED": ["AL"],
    "FLORENCE": ["FLO"], "VIRGINIA": ["GINNY"], "THEODORE": ["TED"], "DOUGLAS": ["DOUG"],
    "RAYMOND": ["RAY"], "LEONARD": ["LEN"], "BEVERLY": ["BEV"], "SANDRA": ["SANDY"], "PAMELA": ["PAM"],
    "CYNTHIA": ["CINDY"], "JUDITH": ["JUDY"], "NANCY": ["NAN"], "VINCENT": ["VINCE"], "PETER": ["PETE"],
}


def _clean_name(raw):
    s = (raw or "").upper()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(IN RE:?|ESTATE OF|TRUST OF|GUARDIANSHIP OF|DECEASED|DEC'D|A/K/A|AKA|F/K/A|N/K/A|DECEDENT)\b", " ", s)
    s = re.sub(r"\b(IN|RE|THE|OF|ESTATE|TRUST)\b", " ", s)
    return s


def variants(raw, natural=True):
    t = [x for x in C.tokens(_clean_name(raw)) if x.isalpha() or x in SUFFIX]
    suffix, keep = "", []
    for x in t:
        if x in SUFFIX:
            suffix = {"2ND": "II", "3RD": "III"}.get(x, x)
        elif x not in ("MR", "MRS", "MS", "DR"):
            keep.append(x)
    t = keep
    if len(t) < 2:
        return []
    if not natural:
        t = t[1:] + t[:1]
    out = []

    def add(first, mids, last):
        if not first or not last or len(first) < 2:
            return
        v = {"first": first, "middles": [m for m in mids if m], "last": last, "suffix": suffix}
        v["firsts"] = sorted({first} | set(NICK.get(first, [])) | {k for k, vs in NICK.items() if first in vs})
        v["label"] = " ".join([first] + v["middles"] + last + ([suffix] if suffix else []))
        key = (first, tuple(v["middles"]), tuple(last))
        if key not in [(o["first"], tuple(o["middles"]), tuple(o["last"])) for o in out]:
            out.append(v)

    add(t[0], t[1:-1], [t[-1]])
    if len(t) >= 3:
        add(t[0], t[1:-2], t[-2:])
    if len(t) >= 4:
        add(t[0], t[1:-2], [t[-2]])
    return out


def split_owner(owner):
    s = (owner or "").upper()
    flags = set()
    if re.search(r"\bLIFE\s*EST|\bL/E\b|\bLE\b", s):
        flags.add("LIFE_ESTATE")
    if re.search(r"\bESTATE\b|\bEST\b|\bHEIRS?\b|\bDECEASED\b|\bDEC'?D\b", s) and "LIFE_ESTATE" not in flags:
        flags.add("ESTATE")
    if re.search(r"\bTR\b|\bTRS\b|TRUST", s):
        flags.add("TRUST")
    if re.search(r"[&+]|\bET\s?AL\b|\bET\s?UX\b|\bAND\b", s):
        flags.add("CO_OWNERS")
    if CORP.search(s):
        flags.add("COMPANY")
    s = re.sub(r"\s+AND\s+", " & ", s)
    segs = []
    for part in re.split(r"[&+;/]| ET AL| ETAL", s):
        tk = [x for x in C.tokens(part) if x not in NOISE and x not in MARK_EST and x not in MARK_TR
              and x not in MARK_LE and not x.isdigit()]
        if tk:
            segs.append(tk)
    return segs, flags


def _mid(om, pm):
    om = [x for x in om if x not in SUFFIX]
    if not om:
        return "none"
    if not pm:
        return "owner_only"
    a, b = om[0], pm[0]
    if a[0] != b[0]:
        if len(pm) > 1 and any(a[0] == p[0] for p in pm[1:]):
            return "match"
        return "conflict"
    if a == b or len(a) == 1 or len(b) == 1:
        return "match_full" if a == b and len(a) > 1 else "match"
    if a.startswith(b) or b.startswith(a):
        return "match"
    return "conflict"


def _suffix(seg_tokens, ps):
    os_ = [x for x in seg_tokens if x in SUFFIX]
    o = {"2ND": "II", "3RD": "III"}.get(os_[0], os_[0]) if os_ else ""
    if o and ps and o != ps:
        return "conflict"
    if o and ps:
        return "same"
    if ps and not o:
        return "person_only"
    if o and not ps:
        return "owner_only"
    return ""


def match_owner(owner, v):
    segs, flags = split_owner(owner)
    if not segs or "COMPANY" in flags:
        return None
    L, n = v["last"], len(v["last"])
    best, head_last = None, None
    for i, seg in enumerate(segs):
        found = None
        core = [x for x in seg if x not in SUFFIX]
        if core[:n] == L and len(core) > n and core[n] in v["firsts"]:
            found = ("LFM", core[n + 1:], core[n] == v["first"])
        elif i > 0 and head_last == L and core and core[0] in v["firsts"] and len(core) <= 3:
            found = ("LFM", core[1:], core[0] == v["first"])
        elif core and core[0] in v["firsts"] and len(core) >= n + 1 and core[-n:] == L:
            found = ("FML", core[1:-n], core[0] == v["first"])
        if i == 0 and core:
            head_last = core[:n] if core[:n] == L else core[:1]
        if not found:
            continue
        order, om, exact_first = found
        mid = _mid(om, v["middles"])
        suf = _suffix(seg, v["suffix"])
        if mid == "conflict" or suf == "conflict":
            continue
        score = 50
        why = ["name %s" % ("LAST FIRST" if order == "LFM" else "FIRST LAST")]
        if not exact_first:
            score -= 5
            why.append("nickname")
        if mid in ("match", "match_full"):
            score += 25 + (5 if mid == "match_full" else 0)
            why.append("middle matches")
        elif mid == "owner_only":
            score -= 5
            why.append("owner has a middle the filings don't")
        if suf == "same":
            score += 5
            why.append("suffix matches")
        elif suf == "person_only":
            score -= 3
        elif suf == "owner_only":
            score -= 10
            why.append("owner has suffix (could be a relative)")
        if order == "FML" and "TRUST" not in flags and "ESTATE" not in flags:
            score -= 5
        if "ESTATE" in flags:
            score += 10
            why.append("owner shows ESTATE/HEIRS")
        cand = {"score": score, "why": why, "position": "primary" if i == 0 else "co-owner", "flags": sorted(flags),
                "variant": v["label"]}
        if best is None or cand["score"] > best["score"]:
            best = cand
    return best
