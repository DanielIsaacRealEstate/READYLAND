# -*- coding: utf-8 -*-
"""Shared helpers for MIRO CASE BOARD: paths, config, logging, console colours.

The Miro access token lives ONLY in miro_config.json (or the MIRO_ACCESS_TOKEN
environment variable). It is never printed and is scrubbed from every log line.
"""
import json, os, re, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "miro_config.json")
STATE_PATH = os.path.join(HERE, "state", "boards_state.json")
LOG_DIR = os.path.join(HERE, "logs")
PREVIEW_DIR = os.path.join(HERE, "preview")

DEFAULT_CONFIG = {
    "access_token": "",
    "board_url": "",
    "api_base": "https://api.miro.com",
    "leads_root": "",
    "master_path": "",
    "legacy_lead_dirs": [],
    "origin_x": None,
    "origin_y": None,
    "frame_gap": 400,
    "request_pause_seconds": 0.12,
    "_help": "Paste your Miro access token into access_token (see README.txt). Never share this file.",
}

# ------------------------------------------------------------------ console
os.system("")  # turn on ANSI colours in the Windows console
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

R = "\033[0m"
def rgb(r, g, b, bold=False):
    return "\033[%s38;2;%d;%d;%dm" % ("1;" if bold else "", r, g, b)
GOLD, DIM, GREEN = rgb(255, 215, 0, True), rgb(190, 150, 20), rgb(60, 220, 120, True)
CYAN, RED, GREY, WHT = rgb(80, 200, 230), rgb(255, 90, 90, True), rgb(130, 130, 130), rgb(240, 240, 240, True)
YEL = rgb(255, 215, 90)


def out(txt="", c=GREY):
    print("  " + c + txt + R)

def rule(c=GREY):
    print("  " + c + "\u2500" * 70 + R)

def box_top(c=DIM):
    print("  " + c + "\u256d" + "\u2500" * 68 + "\u256e" + R)

def box_end(c=DIM):
    print("  " + c + "\u2570" + "\u2500" * 68 + "\u256f" + R)

def box_row(label, val, c=WHT):
    v = str(val)
    if len(v) > 55:
        v = v[:52] + "..."
    print("  " + DIM + "\u2502 " + GREY + ("%-12s" % label) + c + ("%-55s" % v) + DIM + "\u2502" + R)

def banner():
    try:
        from pyfiglet import Figlet
        art = Figlet(font="ansi_shadow", width=100).renderText("MIRO CASE").rstrip("\n").split("\n")
    except Exception:
        art = ["", "   M I R O   C A S E   B O A R D", ""]
    top, bot = (150, 255, 180), (0, 140, 70)
    n = max(1, len(art) - 1)
    print()
    for i, ln in enumerate(art):
        k = i / n
        col = rgb(*[int(top[j] + (bot[j] - top[j]) * k) for j in range(3)], bold=True)
        print("  " + col + ln + R)
    out("READY LAND BUYERS  -  investigation board for one deal at a time", GOLD)
    out("Spreadsheet = pipeline.  Miro = the case file.", GREY)
    print()

# ------------------------------------------------------------------ config
def load_config():
    cfg = dict(DEFAULT_CONFIG)
    created = False
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8-sig") as f:
                cfg.update(json.load(f) or {})
        except Exception as e:
            cfg["_config_error"] = "miro_config.json could not be read (%s). Fix or delete it." % e
    else:
        try:
            save_config(cfg)
            created = True
        except Exception:
            pass
    env = os.environ.get("MIRO_ACCESS_TOKEN", "").strip()
    if env:
        cfg["access_token"] = env
    cfg["_created"] = created
    return cfg


def save_config(cfg):
    clean = {k: v for k, v in cfg.items() if not k.startswith("_") or k == "_help"}
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2)
    os.replace(tmp, CONFIG_PATH)


def board_id_from(url_or_id):
    """https://miro.com/app/board/uXjVEKCjLko=/?x=1 -> uXjVEKCjLko="""
    s = (url_or_id or "").strip()
    if not s:
        return ""
    m = re.search(r"/board/([^/?#]+)", s)
    if m:
        s = m.group(1)
    s = s.strip("/")
    return s if re.match(r"^[A-Za-z0-9_\-=%]+$", s) else ""


def readyland_root():
    """C:\\...\\READYLAND when this tool sits in READYLAND\\tools\\miro_case_board."""
    p = os.path.abspath(os.path.join(HERE, "..", ".."))
    return p if os.path.isdir(os.path.join(p, "core")) or os.path.exists(os.path.join(p, "config.json")) else ""


def rl_config():
    root = readyland_root()
    p = os.path.join(root, "config.json") if root else ""
    if p and os.path.exists(p):
        try:
            with open(p, encoding="utf-8-sig") as f:
                return json.load(f) or {}
        except Exception:
            pass
    return {}


def leads_root(cfg):
    if cfg.get("leads_root"):
        return cfg["leads_root"]
    r = rl_config().get("leads_root")
    if r:
        return r
    root = readyland_root()
    return os.path.join(root, "LEADS") if root else ""


def master_path(cfg):
    if cfg.get("master_path"):
        return cfg["master_path"]
    lr = leads_root(cfg)
    return os.path.join(lr, "MASTER_LEADS.xlsx") if lr else ""


def legacy_dirs(cfg):
    d = list(cfg.get("legacy_lead_dirs") or []) + list(rl_config().get("legacy_lead_dirs") or [])
    d.append(os.path.join(os.path.expanduser("~"), "Desktop", "LEE PROBATE", "leads"))
    seen, res = set(), []
    for x in d:
        if x and x.lower() not in seen:
            seen.add(x.lower()); res.append(x)
    return res

# ------------------------------------------------------------------ logging
_SECRETS = set()

def register_secret(s):
    if s and len(s) >= 8:
        _SECRETS.add(s)

def scrub(text):
    t = str(text)
    for s in _SECRETS:
        t = t.replace(s, "***")
    t = re.sub(r"(Bearer\s+)[A-Za-z0-9_\-\.=]{8,}", r"\1***", t)
    return t

_log_fh = None
def log(msg):
    global _log_fh
    try:
        if _log_fh is None:
            os.makedirs(LOG_DIR, exist_ok=True)
            _log_fh = open(os.path.join(LOG_DIR, "case_board_%s.log" % time.strftime("%Y%m%d")), "a", encoding="utf-8")
        _log_fh.write("%s  %s\n" % (time.strftime("%H:%M:%S"), scrub(msg)))
        _log_fh.flush()
    except Exception:
        pass

def log_exc(where):
    log("EXC in %s\n%s" % (where, traceback.format_exc()))

# ------------------------------------------------------------------ state
def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"boards": {}}

def save_state(st):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_PATH)

def norm_key(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())
