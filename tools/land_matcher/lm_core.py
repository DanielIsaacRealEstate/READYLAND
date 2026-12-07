"""LAND MATCHER - shared helpers (paths, config, logging, text normalising)."""
import datetime, json, os, re, sys, traceback

TOOL = os.path.dirname(os.path.abspath(__file__))
# READYLAND root = ...\READYLAND\tools\land_matcher -> up two
ROOT = os.path.dirname(os.path.dirname(TOOL))
DATA = os.path.join(TOOL, "data")
LOGS = os.path.join(TOOL, "logs")
STATE = os.path.join(TOOL, "state")
for _d in (DATA, LOGS, STATE):
    os.makedirs(_d, exist_ok=True)

DEFAULTS = {
    "min_value": 100000,          # vacant parcels at/above this just value are the main rows
    "package_total": True,        # also keep smaller vacant lots when the same owner's vacant total >= min_value
    "counties": ["Lee", "Lake"],
    "roll_max_age_days": 45,      # re-check the state roll for a newer file after this many days
    "live_lee": True,             # confirm Lee parcels on the county's live parcel layer
    "ocr": True,                  # OCR scanned pages only when a key filing has no text layer
    "ocr_max_pages_per_lead": 8,
    "extra_lead_dirs": [],
    "output_xlsx": "",            # blank = READYLAND\\LEADS\\LAND_MATCHES.xlsx
}


def readyland_cfg():
    p = os.path.join(ROOT, "config.json")
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def cfg():
    c = dict(DEFAULTS)
    p = os.path.join(TOOL, "config.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8-sig") as f:
                c.update(json.load(f) or {})
        except Exception:
            pass
    else:
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(DEFAULTS, f, indent=2)
        except Exception:
            pass
    return c


def leads_roots():
    """Every folder that holds lead runs: READYLAND\\LEADS + the legacy LEE PROBATE leads."""
    rc = readyland_cfg()
    roots = []
    lr = rc.get("leads_root") or os.path.join(ROOT, "LEADS")
    roots.append(lr)
    for d in (rc.get("legacy_lead_dirs") or []):
        roots.append(d)
    roots.append(os.path.join(os.path.expanduser("~"), "Desktop", "LEE PROBATE", "leads"))
    roots += cfg().get("extra_lead_dirs") or []
    out, seen = [], set()
    for r in roots:
        k = os.path.normcase(os.path.abspath(r))
        if k not in seen and os.path.isdir(r):
            seen.add(k)
            out.append(r)
    return out


def output_xlsx():
    o = cfg().get("output_xlsx")
    if o:
        return o
    rc = readyland_cfg()
    lr = rc.get("leads_root") or os.path.join(ROOT, "LEADS")
    os.makedirs(lr, exist_ok=True)
    return os.path.join(lr, "LAND_MATCHES.xlsx")


class Log:
    def __init__(self, name="land_matcher"):
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = os.path.join(LOGS, "%s_%s.log" % (name, ts))
        self.err_path = os.path.join(LOGS, "errors.csv")
        self.quiet = False
        self.errors = 0

    def __call__(self, msg, show=True):
        line = "%s  %s" % (datetime.datetime.now().strftime("%H:%M:%S"), msg)
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
        if show and not self.quiet:
            try:
                print("  " + msg, flush=True)
            except Exception:
                pass

    def error(self, record, stage, exc):
        self.errors += 1
        new = not os.path.exists(self.err_path)
        try:
            with open(self.err_path, "a", encoding="utf-8") as f:
                if new:
                    f.write("time,record,stage,error\n")
                e = ("%s: %s" % (type(exc).__name__, exc)).replace('"', "'").replace("\n", " ")[:300]
                f.write('%s,"%s","%s","%s"\n' % (datetime.datetime.now().isoformat(timespec="seconds"),
                                                  str(record).replace('"', "'"), stage, e))
            with open(self.path, "a", encoding="utf-8") as f:
                f.write("ERROR %s %s\n%s\n" % (record, stage, traceback.format_exc()))
        except Exception:
            pass
        self("  ! skipped %s at %s (%s) - logged" % (record, stage, type(exc).__name__))


def atomic_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, default=str)
    os.replace(tmp, path)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


# ------------------------------------------------------------------ text helpers
def tokens(s):
    s = (s or "").upper().replace("\u2019", "'").replace("'", "").replace("`", "")
    s = re.sub(r"[^A-Z0-9&+/ ]", " ", s.replace("-", " ").replace(",", " "))
    return [t for t in s.split() if t]


STREET_TYPES = ("ST|STREET|AVE|AVENUE|AV|RD|ROAD|DR|DRIVE|BLVD|BOULEVARD|LN|LANE|CT|COURT|WAY|PL|PLACE|TER|TERRACE|TERR|"
                "CIR|CIRCLE|PKWY|PARKWAY|HWY|HIGHWAY|TRL|TRAIL|LOOP|PT|POINT|SQ|ROW|RUN|PATH|PASS|CV|COVE|XING|BND|BEND|"
                "HOLW|CRES|ALY|EXT|LNDG|PIKE|WALK")
DIRS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW", "NORTH", "SOUTH", "EAST", "WEST"}
STYPE_SET = set(STREET_TYPES.split("|"))


def addr_key(a):
    """'1234 SW Village Pkwy Apt 3' -> '1234 VILLAGE'. '' when no house number."""
    t = tokens(a)
    if not t or not re.match(r"^\d{1,6}[A-Z]?$", t[0]):
        return ""
    num = t[0]
    rest = [x for x in t[1:] if x not in DIRS]
    words = []
    for x in rest:
        if x in STYPE_SET or x in ("APT", "UNIT", "STE", "LOT", "#"):
            break
        words.append(x)
        if len(words) == 2:
            break
    if not words:
        return ""
    return num + " " + words[0]


def money(v):
    try:
        return int(float(v or 0))
    except Exception:
        return 0


DOR_DESC = {
    "000": "Vacant residential", "010": "Vacant commercial", "040": "Vacant industrial",
    "070": "Vacant institutional", "099": "Acreage, not ag", "050": "Improved agricultural",
    "051": "Cropland I", "052": "Cropland II", "053": "Cropland III", "054": "Timberland 90+",
    "055": "Timberland 80-89", "056": "Timberland 70-79", "057": "Timberland 60-69",
    "058": "Timberland 50-59", "059": "Timberland not classified", "060": "Grazing land I",
    "061": "Grazing land II", "062": "Grazing land III", "063": "Grazing land IV", "064": "Grazing land V",
    "065": "Grazing land VI", "066": "Orchard/groves", "067": "Poultry/bees/fish", "068": "Dairies/feed lots",
    "069": "Ornamentals/misc ag", "001": "Single family", "002": "Mobile home", "003": "Multi-family 10+",
    "004": "Condominium", "005": "Co-op", "006": "Retirement home", "007": "Misc residential",
    "008": "Multi-family <10", "009": "Residential common area", "011": "Stores", "017": "Office",
    "028": "Parking/MH park", "094": "Rights-of-way", "095": "Rivers/lakes/submerged", "096": "Waste/marsh/swamp",
    "097": "Outdoor recreation", "086": "County", "089": "Municipal",
}
VACANT = {"000", "010", "040", "070", "099"} | {"%03d" % i for i in range(50, 70)}


def dor3(code):
    c = re.sub(r"\D", "", str(code or ""))
    return c.zfill(3)[-3:] if c else ""


def dor_desc(code):
    c = dor3(code)
    return DOR_DESC.get(c, "DOR " + c if c else "")
