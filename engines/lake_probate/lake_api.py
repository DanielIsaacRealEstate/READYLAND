"""ShowCaseWeb (equivant) JSON client for the Lake County Clerk court records.

Learned from live traffic on 2026-12-07 (the portal's own AngularJS bundle):
  POST sci/account/authenticate            {"username","password"} -> {"access_token"}
  GET  sci/case/search?<params>            -> [case rows]        (HARD CAP 201 rows)
  GET  sci/case/{sid}/parties              -> [party rows]
  GET  sci/case/{sid}/party/{pid}/partyattorneys
  GET  sci/case/{sid}/dockets              -> [docket rows]
  POST sci/docket/{sid}/docketsKey?searchable=true   [docketIDs] -> "key" (text)
  POST sci/docket/document  {"Key": key}   -> merged PDF bytes for that key

Read-only: this client only logs in, searches, reads and downloads.
Nothing here submits, requests or changes anything on the portal.
"""
import json
import os
import re
import time

BASE = "https://courtrecords.lakecountyclerk.org/"

# The portal returns at most 201 rows for any one search (proven live 2026-12-07:
# a year, a half-year, a month and a single day all stop dead at 201).
SEARCH_CAP = 201

# Court type IDs from GET sci/courttypes/list
COURT_TYPES = {
    "probate": 23,          # Probate/Guardianship
    "guardianship": 24,
    "circuit civil": 8,
    "county civil": 33,
    "domestic relations": 7,
    "small claims": 11,
}


class AuthFailed(Exception):
    """The portal refused the sign-in."""


class AuthExpired(Exception):
    """The token stopped working mid-run; the caller should log in again."""


def norm_date(s):
    """'2026-12-01' / '12/1/2026' / '12-01-2026' -> '12/01/2026' (portal format)."""
    s = str(s or "").strip()
    if not s:
        return ""
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", s)
    if m:
        return "%02d/%02d/%s" % (int(m.group(2)), int(m.group(3)), m.group(1))
    m = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$", s)
    if m:
        return "%02d/%02d/%s" % (int(m.group(1)), int(m.group(2)), m.group(3))
    return s


def portal_date(iso):
    """'2026-12-01T10:50:00' -> '12/01/2026'."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return "%s/%s/%s" % (m.group(2), m.group(3), m.group(1)) if m else ""


def clean(s):
    """One-line text from a portal value."""
    return re.sub(r"\s+", " ", str(s or "")).strip()


class LakeAPI:
    def __init__(self, fx, creds, log=print):
        self.fx = fx
        self.creds = creds
        self.log = log
        self.token = ""
        self.expires = 0.0
        self.requests = 0

    # ---------------------------------------------------------------- plumbing
    def _call(self, path, method="get", json_body=None, raw=False, retry=3, timeout=None):
        """One API call. Returns (status, text_or_bytes). Re-logs in once on 401."""
        url = BASE + path
        extra = {"timeout": timeout} if timeout else {}
        hdr = {"Accept": "application/json, text/plain, */*", "Referer": BASE,
               "X-Requested-With": "XMLHttpRequest"}
        if self.token:
            hdr["Authorization"] = "Bearer " + self.token
        last = None
        for attempt in range(1, retry + 1):
            try:
                if json_body is not None:
                    page = self.fx.post(url, json=json_body, headers=hdr, **extra)
                else:
                    page = self.fx.get(url, headers=hdr, **extra)
            except Exception as e:
                last = e
                time.sleep(min(2 * attempt, 8))
                continue
            self.requests += 1
            status = getattr(page, "status", 0)
            body = getattr(page, "body", b"") or b""
            if not isinstance(body, (bytes, bytearray)):
                body = str(body).encode("utf-8", "ignore")
            if status == 401:
                raise AuthExpired("portal token rejected (HTTP 401)")
            if status in (403, 429, 500, 502, 503, 504):
                last = RuntimeError("HTTP %s from %s" % (status, path))
                time.sleep(min(4 * attempt, 20))
                continue
            if raw:
                return status, bytes(body)
            text = body.decode("utf-8", "replace")
            if not text.strip() and hasattr(page, "html"):
                text = page.html or ""
            return status, text
        raise last or RuntimeError("no answer from %s" % path)

    def login(self):
        """Exchange the login file for a bearer token. Never logs the values."""
        st, text = self._call("sci/account/authenticate", method="post",
                              json_body={"username": self.creds.get("username", ""),
                                         "password": self.creds.get("password", "")})
        try:
            j = json.loads(text)
        except Exception:
            j = {}
        if st != 200 or not j.get("access_token"):
            msg = clean(j.get("error_description") or j.get("message") or text[:160])
            raise AuthFailed("the portal refused the sign-in (%s)" % (msg or "HTTP %s" % st))
        self.token = j["access_token"]
        self.expires = time.time() + float(j.get("expires_in") or 3600) - 60
        return True

    def ensure_token(self):
        if not self.token or time.time() > self.expires:
            self.login()

    def _json(self, path, method="get", json_body=None):
        self.ensure_token()
        try:
            st, text = self._call(path, method=method, json_body=json_body)
        except AuthExpired:
            self.log("  session expired - signing in again")
            self.login()
            st, text = self._call(path, method=method, json_body=json_body)
        try:
            return json.loads(text)
        except Exception:
            raise RuntimeError("portal sent something other than JSON from %s (HTTP %s): %s"
                               % (path.split("?")[0], st, clean(text)[:120]))

    # ------------------------------------------------------------------ search
    def search(self, **params):
        """Case search. Returns (rows, truncated). rows are raw portal rows."""
        params = {k: v for k, v in params.items() if v not in (None, "", [])}
        params.setdefault("OneRowPerCase", "true")
        q = "&".join("%s=%s" % (k, _enc(v)) for k, v in params.items())
        data = self._json("sci/case/search?" + q)
        if not isinstance(data, list):
            data = []
        uniq, seen = [], set()
        for r in data:
            cn = clean(r.get("caseNumber")).upper()
            if cn and cn not in seen:
                seen.add(cn)
                uniq.append(r)
        return uniq, len(data) >= SEARCH_CAP

    def parties(self, sid):
        return self._json("sci/case/%s/parties" % sid) or []

    def attorneys(self, sid, party_id):
        try:
            d = self._json("sci/case/%s/party/%s/partyattorneys" % (sid, party_id))
        except Exception:
            return []
        return d if isinstance(d, list) else []

    def dockets(self, sid):
        return self._json("sci/case/%s/dockets" % sid) or []

    def document(self, sid, docket_ids):
        """PDF bytes for these dockets (the portal merges them for one key)."""
        self.ensure_token()
        try:
            st, text = self._call("sci/docket/%s/docketsKey?searchable=true" % sid,
                                  method="post", json_body=list(docket_ids))
        except AuthExpired:
            self.login()
            st, text = self._call("sci/docket/%s/docketsKey?searchable=true" % sid,
                                  method="post", json_body=list(docket_ids))
        key = clean(text).strip('"')
        if not key or len(key) > 200:
            raise RuntimeError("no document key came back (HTTP %s)" % st)
        # Court PDFs run to 13 MB and more, so this one gets a long leash.
        st, blob = self._call("sci/docket/document", method="post",
                              json_body={"Key": key}, raw=True, retry=2, timeout=300)
        return blob


def _enc(v):
    from urllib.parse import quote_plus
    if isinstance(v, bool):
        v = "true" if v else "false"
    return quote_plus(str(v))


def is_viewable(d):
    """A docket whose image we may open now (never a 'view on request' filing)."""
    return bool(d.get("hasImages")) and not d.get("vor") and not d.get("notViewable") \
        and not d.get("sealed")


def needs_request(d):
    """Flag only - the engine must never request these."""
    return bool(d.get("vor") or d.get("vorPending"))
