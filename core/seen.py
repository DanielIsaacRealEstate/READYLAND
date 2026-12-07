"""Per-engine memory of what has already been pulled (key = county|record#).

runs\\_seen\\<engine>.json  {"records": {"LEE|26CP000647": {"folder":..., "complete":true, "ts":...}},
                             "meta": {"last_success_to": "12/06/2026"}}
"""
import json, os, re, time
from .paths import runs_root
from .safety import atomic_json


def _path(engine):
    d = os.path.join(runs_root(), "_seen")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, engine + ".json")


def key(county, record):
    return "%s|%s" % ((county or "").upper(), re.sub(r"[^A-Z0-9]", "", (record or "").upper()))


class Seen:
    def __init__(self, engine):
        self.engine = engine
        self.p = _path(engine)
        self.d = {"records": {}, "meta": {}}
        if os.path.exists(self.p):
            try:
                self.d = json.load(open(self.p, encoding="utf-8"))
                self.d.setdefault("records", {}); self.d.setdefault("meta", {})
            except Exception:
                os.replace(self.p, self.p + ".corrupt")

    def get(self, county, record):
        """Info dict if this record was fully pulled before AND its folder still exists."""
        v = self.d["records"].get(key(county, record))
        if v and v.get("complete") and v.get("folder") and os.path.isdir(v["folder"]):
            return v
        return None

    def mark(self, county, record, folder, complete=True, **extra):
        v = {"folder": folder, "complete": bool(complete), "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
        v.update(extra)
        self.d["records"][key(county, record)] = v
        atomic_json(self.p, self.d)

    def meta(self, k, default=None):
        return self.d["meta"].get(k, default)

    def set_meta(self, **kw):
        self.d["meta"].update(kw)
        atomic_json(self.p, self.d)
