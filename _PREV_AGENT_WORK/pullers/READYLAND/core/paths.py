"""Where everything lives. READYLAND root = parent of this core folder."""
import json, os

CORE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(CORE)
CONFIG_PATH = os.path.join(ROOT, "config.json")

DEFAULT_CONFIG = {
    "leads_root": os.path.join(ROOT, "LEADS"),
    "proxy": {"default": None},
    "ocr": False,
    "ocr_max_pages_per_doc": 3,
    "ocr_max_pages_per_lead": 8,
    "show_browser": False,
    "legacy_lead_dirs": [os.path.join(os.path.expanduser("~"), "Desktop", "LEE PROBATE", "leads")],
}


def config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8-sig") as f:
                cfg.update(json.load(f) or {})
        except Exception:
            pass
    else:
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_CONFIG, f, indent=2)
        except Exception:
            pass
    return cfg


def leads_root():
    p = config().get("leads_root") or DEFAULT_CONFIG["leads_root"]
    os.makedirs(p, exist_ok=True)
    return p


def master_path():
    return os.path.join(leads_root(), "MASTER_LEADS.xlsx")


def calllist_path():
    return os.path.join(leads_root(), "CALL_LIST.xlsx")


def runs_root():
    p = os.path.join(ROOT, "runs")
    os.makedirs(p, exist_ok=True)
    return p


def proxy_for(engine_id):
    px = config().get("proxy") or {}
    if isinstance(px, str):
        return px or None
    return px.get(engine_id) or px.get("default") or None
