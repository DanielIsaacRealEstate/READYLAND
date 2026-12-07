"""Name variations for party searches.

Accepts "SMITH, JOHN A JR", "SMITH JOHN A", "John A. Smith Jr." and returns
structured variants: dicts {last, first, middle, label} plus flat strings.
"""
import re

SUFFIXES = {"JR", "SR", "II", "III", "IV", "V", "ESQ", "MD", "PHD"}
PARTICLES = {"DE", "DEL", "DELA", "LA", "VAN", "VON", "DA", "DI", "MC", "MAC", "ST", "LE"}


def parse(raw):
    s = (raw or "").upper().replace(".", " ").replace("\u2019", "'").strip()
    s = re.sub(r"\b(ESTATE OF|EST OF|EST|DECEASED|DEC'D|ET AL|ETAL|ETUX|ET UX)\b", " ", s)
    suffix = ""
    toks = [t for t in re.split(r"[\s]+", s.replace(",", " , ")) if t]
    keep = []
    for t in toks:
        if t.strip(",") in SUFFIXES:
            suffix = t.strip(",")
        else:
            keep.append(t)
    s2 = " ".join(keep)
    if "," in s2:
        last, rest = [x.strip() for x in s2.split(",", 1)]
        parts = rest.split()
        first = parts[0] if parts else ""
        middle = " ".join(parts[1:])
    else:
        parts = s2.split()
        if len(parts) == 1:
            return {"last": parts[0], "first": "", "middle": "", "suffix": suffix}
        # Heuristic: input typed "First M Last" if mixed case originally and last token long,
        # property-appraiser style "LAST FIRST M" if all caps. Caller can force with a comma.
        if raw and raw.strip() != raw.strip().upper():
            j = len(parts) - 1
            while j - 1 >= 1 and parts[j - 1] in PARTICLES:
                j -= 1
            first, last = parts[0], " ".join(parts[j:])
            middle = " ".join(parts[1:j])
        else:
            last, first = parts[0], parts[1]
            middle = " ".join(parts[2:])
    return {"last": last, "first": first, "middle": middle, "suffix": suffix}


def variants(raw, wildcard="*"):
    """Ordered, de-duplicated search variants (most specific first)."""
    p = parse(raw)
    last, first, mid = p["last"], p["first"], p["middle"]
    mi = mid[:1] if mid else ""
    out = []

    def add(l, f, m, label):
        l = re.sub(r"[^A-Z\- *]", "", l).strip()
        f = re.sub(r"[^A-Z\- *]", "", f).strip()
        m = re.sub(r"[^A-Z*]", "", m).strip()
        key = (l, f, m)
        if l and key not in [(o["last"], o["first"], o["middle"]) for o in out]:
            out.append({"last": l, "first": f, "middle": m, "label": label})

    if first:
        if mid:
            add(last, first, mid, "full")
            if len(mid) > 1:
                add(last, first, mi, "middle initial")
        add(last, first, "", "last + first")
        if len(first) >= 3 and wildcard:
            add(last, first[:3] + wildcard, "", "first-name wildcard")
        # nicknames
        for nick in NICK.get(first, []):
            add(last, nick, "", "nickname " + nick)
        # hyphen / double last names
        if "-" in last or " " in last:
            for piece in re.split(r"[- ]", last):
                if len(piece) >= 3:
                    add(piece, first, "", "part of last name")
        if p["suffix"]:
            pass  # portals ignore suffixes; the plain name already covers it
        if "'" in last:
            add(last.replace("'", " "), first, "", "apostrophe as space")
        # first and last swapped (data-entry errors)
        add(first, last, "", "swapped")
    else:
        add(last, "", "", "last only")
    return out


def as_strings(vs):
    return [" ".join(x for x in (v["last"], v["first"], v["middle"]) if x) for v in vs]


NICK = {
    "WILLIAM": ["BILL", "WILL"], "ROBERT": ["BOB", "ROB"], "RICHARD": ["DICK", "RICK"],
    "JAMES": ["JIM"], "JOHN": ["JACK"], "MARGARET": ["PEGGY", "MAGGIE"], "ELIZABETH": ["BETTY", "LIZ"],
    "CHARLES": ["CHUCK"], "THOMAS": ["TOM"], "JOSEPH": ["JOE"], "EDWARD": ["ED"], "PATRICIA": ["PAT"],
    "KATHERINE": ["KATHY"], "CATHERINE": ["CATHY"], "MICHAEL": ["MIKE"], "DANIEL": ["DAN"],
    "ANTHONY": ["TONY"], "DONALD": ["DON"], "RONALD": ["RON"], "GERALD": ["JERRY"],
    "BARBARA": ["BARB"], "DOROTHY": ["DOT"], "SUSAN": ["SUE"], "DEBORAH": ["DEBBIE"],
}
