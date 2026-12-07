"""Portal logins. Local json files only; values are never printed or logged.

Lookup order for name N:
  1. READYLAND\\creds\\N.json
  2. READYLAND\\creds\\_paths.json -> {"N": "C:\\\\path\\\\to\\\\existing.json"}
"""
import json, os
from .paths import ROOT

CREDS_DIR = os.path.join(ROOT, "creds")


class CredsMissing(Exception):
    pass


def creds_file(name):
    if not name:
        return None
    p = os.path.join(CREDS_DIR, name + ".json")
    if os.path.exists(p):
        return p
    idx = os.path.join(CREDS_DIR, "_paths.json")
    if os.path.exists(idx):
        try:
            m = json.load(open(idx, encoding="utf-8-sig"))
            q = m.get(name)
            if q and os.path.exists(q):
                return q
        except Exception:
            pass
    return None


def load(name, fields=None):
    """Return the creds dict. Raises CredsMissing naming the file to fill (no values)."""
    p = creds_file(name)
    if not p:
        os.makedirs(CREDS_DIR, exist_ok=True)
        tpl = os.path.join(CREDS_DIR, name + ".json")
        if not os.path.exists(tpl):
            with open(tpl + ".example", "w", encoding="utf-8") as f:
                json.dump({k: "" for k in (fields or ["username", "password"])}, f, indent=1)
        raise CredsMissing(f"login file missing: {tpl}  (copy {name}.json.example, fill it in)")
    try:
        d = json.load(open(p, encoding="utf-8-sig"))
    except Exception:
        raise CredsMissing(f"login file unreadable (not valid JSON): {p}")
    empty = [k for k in (fields or []) if not str(d.get(k, "")).strip()]
    if empty:
        raise CredsMissing(f"login file {p} has empty field(s): {', '.join(empty)}")
    return d


def status(name, fields=None):
    """'ok' / 'missing' / 'incomplete' - safe to show, reveals no values."""
    try:
        load(name, fields)
        return "ok"
    except CredsMissing as e:
        return "incomplete" if "empty field" in str(e) or "unreadable" in str(e) else "missing"
