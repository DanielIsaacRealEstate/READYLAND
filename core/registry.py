"""Engines = folders in READYLAND\\engines\\<id>\\ with a manifest.json."""
import json, os
from .paths import ROOT

ENGINES = os.path.join(ROOT, "engines")


def load_all():
    out = []
    if not os.path.isdir(ENGINES):
        return out
    for d in sorted(os.listdir(ENGINES)):
        mp = os.path.join(ENGINES, d, "manifest.json")
        if not os.path.exists(mp):
            continue
        try:
            m = json.load(open(mp, encoding="utf-8-sig"))
        except Exception as e:
            out.append({"id": d, "name": d, "broken": "manifest.json is not valid JSON: %s" % e})
            continue
        m.setdefault("id", d)
        m["dir"] = os.path.join(ENGINES, d)
        out.append(m)
    return out
