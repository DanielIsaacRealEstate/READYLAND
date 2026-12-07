"""Join heirs / petitioners to Florida voter-file phones and emails."""
import os, re, sqlite3
from voter_index import addr_key

SUFFIX = {"JR", "SR", "II", "III", "IV", "V"}
ZIP = re.compile(r"\b(\d{5})(?:-\d{4})?\b")


def split_name(n):
    n = re.sub(r"\(.*?\)", " ", n or "")
    if "," in n and len(n.split(",")[0].split()) == 1 and not re.search(r",\s*(jr|sr|ii|iii|iv)\b", n, re.I):
        last, rest = n.split(",", 1)
        toks = rest.split() + [last]
    else:
        toks = n.replace(",", " ").split()
    toks = [re.sub(r"[^A-Za-z'\-]", "", t).upper() for t in toks]
    toks = [t for t in toks if t and t not in SUFFIX]
    if len(toks) < 2:
        return None
    first, last = toks[0], toks[-1]
    mid = toks[1][0] if len(toks) > 2 else ""
    return first, mid, last


def norm_city(c):
    c = re.sub(r"[^A-Z ]", " ", (c or "").upper())
    c = re.sub(r"\b(ST|STE)\b", "SAINT", c)
    c = re.sub(r"\bN\b", "NORTH", c); c = re.sub(r"\bFT\b", "FORT", c); c = re.sub(r"\bPT\b", "PORT", c)
    return re.sub(r"\s+", " ", c).strip()


def parse_addr(a):
    a = a or ""
    z = ZIP.findall(a)
    zip5 = z[-1] if z else ""
    parts = [p.strip() for p in a.split(",") if p.strip()]
    street = parts[0] if parts and parts[0][:1].isdigit() else ""
    city = ""
    m = re.search(r",?\s*([A-Za-z .'\-]+?),?\s+(?:FL|Florida)\b", a, re.I)
    if m:
        city = m.group(1).strip().upper()
        city = city.split(",")[-1].strip()
    fl = bool(re.search(r"\b(FL|Florida)\b", a, re.I))
    return street, city, zip5, fl


class VoterDB:
    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        self.db.row_factory = sqlite3.Row
        try:
            self.source = dict(self.db.execute("select k,v from meta").fetchall()).get("source", "FL voter file")
        except Exception:
            self.source = "FL voter file"

    def person(self, name, address=""):
        sp = split_name(name)
        if not sp:
            return []
        first, mid, last = sp
        street, city, zip5, fl = parse_addr(address)
        if address and not fl and zip5:
            return []  # lives out of state; FL voter file can't help
        rows = self.db.execute("select * from voters where last=? and first=?", (last, first)).fetchall()
        if not rows and len(first) > 3:
            rows = self.db.execute("select * from voters where last=? and first like ?", (last, first[:3] + "%")).fetchall()
        out = []
        ak = addr_key(street, zip5) if street else ""
        for r in rows:
            score, why = 0, []
            if zip5 and zip5 in (r["res_zip"], r["mail_zip"]):
                score += 3; why.append("zip")
            if city and norm_city(city) in (norm_city(r["res_city"]), norm_city(r["mail_city"])):
                score += 2; why.append("city")
            if ak and ak == r["addr_key"]:
                score += 4; why.append("street")
            if mid and r["middle"][:1] == mid:
                score += 1; why.append("middle")
            out.append((score, why, r))
        if not out:
            return []
        good = [x for x in out if x[0] >= 3]
        if not good and not address and len(out) == 1:
            good = [(1, ["name-only, unique in FL"], out[0][2])]
        res = []
        for score, why, r in sorted(good, key=lambda x: -x[0])[:3]:
            res.append({"phone": self._fmt(r["phone"]), "email": r["email"], "voter_name": f"{r['first']} {r['middle']} {r['last']}".replace("  ", " "),
                        "voter_addr": f"{r['res_addr']}, {r['res_city']} FL {r['res_zip']}", "dob": r["dob"],
                        "score": score, "why": "+".join(why), "source": self.source})
        return res

    def at_address(self, address, exclude_last=None):
        street, city, zip5, fl = parse_addr(address)
        if not street or not zip5:
            return []
        ak = addr_key(street, zip5)
        if not ak:
            return []
        res = []
        for r in self.db.execute("select * from voters where addr_key=?", (ak,)).fetchall():
            res.append({"phone": self._fmt(r["phone"]), "email": r["email"], "voter_name": f"{r['first']} {r['middle']} {r['last']}".replace("  ", " "),
                        "voter_addr": f"{r['res_addr']}, {r['res_city']} FL {r['res_zip']}", "dob": r["dob"],
                        "score": 4, "why": "same address", "source": self.source})
        return res

    @staticmethod
    def _fmt(p):
        p = re.sub(r"\D", "", p or "")
        return f"({p[:3]}) {p[3:6]}-{p[6:]}" if len(p) == 10 else ""


def find_db(*cands):
    for c in cands:
        if c and os.path.exists(c):
            return VoterDB(c)
    return None
