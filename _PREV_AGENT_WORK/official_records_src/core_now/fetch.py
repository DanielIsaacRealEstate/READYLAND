"""READYLAND fetch layer - Scrapling first, for every engine.

Tiers (escalate automatically when a tier is blocked):
  1. Scrapling Fetcher / FetcherSession  (curl_cffi, real Chrome TLS fingerprint) - fast
  2. Scrapling StealthyFetcher / StealthySession (patched Chrome, solves Cloudflare)
     (or DynamicFetcher / PlayWrightFetcher on older Scrapling versions)
  3. Camoufox (stealth Firefox) if installed
  4. zendriver real-Chrome session - for logged-in / Akamai portals (engines drive it;
     see core.fetch.zendriver_session) - parse its HTML with Fetch.parse().

Everything has timeouts, retries with backoff, block detection, and adaptive
selectors (Scrapling remembers an element and finds it again after a layout change).

    from core.fetch import Fetch
    f = Fetch(job)                       # or Fetch(engine_id=..., profile_dir=..., proxy=..., log=print)
    page = f.get("https://...")          # Page(status, url, html, body, sel)
    rows = f.pick(page, "results_rows", ["table#grid tr", "table.results tr", "//table//tr[td]"])
    f.download(url, path)                # validates PDF/image bytes, same cookies
"""
import os, re, time
from .safety import Blocked, GeoBlocked, SiteChanged, backoff

BLOCK_MARKERS = ("Access Denied", "errors.edgesuite.net", "Challenge Validation", "cf-chl", "Just a moment...",
                 "Attention Required", "captcha", "g-recaptcha", "hcaptcha", "Request unsuccessful. Incapsula",
                 "Pardon Our Interruption", "are you a robot", "px-captcha")
GEO_MARKERS = ("not available in your country", "not available in your region", "geo", "only available to users in the united states")


def is_blocked(status, html):
    h = (html or "")[:20000]
    if status in (401, 403, 429, 503):
        return True
    return any(m.lower() in h.lower() for m in BLOCK_MARKERS)


def is_geo(status, html):
    h = (html or "")[:8000].lower()
    return status in (403, 451) and any(m in h for m in GEO_MARKERS)


class Page:
    def __init__(self, status, url, html, body=b"", sel=None, tier=""):
        self.status, self.url, self.html, self.body, self.sel, self.tier = status, url, html, body, sel, tier

    def __repr__(self):
        return "<Page %s %s via %s len=%d>" % (self.status, self.url[:60], self.tier, len(self.html or ""))


def _scrapling():
    import scrapling.fetchers as F
    return F


class Fetch:
    def __init__(self, job=None, engine_id=None, profile_dir=None, proxy=None, log=None,
                 timeout=45, tries=4, min_gap=1.0, headless=True):
        if job is not None:
            engine_id = engine_id or job.d.get("engine")
            profile_dir = profile_dir or job.d.get("profile_dir")
            proxy = proxy or job.d.get("proxy")
            log = log or job.log
            self.run_dir = job.run_dir
        else:
            self.run_dir = None
        self.engine_id = engine_id or "generic"
        self.profile_dir = profile_dir
        self.proxy = proxy
        self.log = log or (lambda m: None)
        self.timeout, self.tries, self.min_gap, self.headless = timeout, tries, min_gap, headless
        self._last = 0.0
        self._http = None
        self._stealth = None
        self.tier = 1
        base = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
        self.adaptive_db = os.path.join(base, "READYLAND", "adaptive", self.engine_id + ".db")
        os.makedirs(os.path.dirname(self.adaptive_db), exist_ok=True)

    # ------------------------------------------------------------ sessions
    def http(self):
        if self._http is None:
            F = _scrapling()
            kw = {"impersonate": "chrome", "stealthy_headers": True, "timeout": self.timeout,
                  "retries": 1, "follow_redirects": True}
            if self.proxy:
                kw["proxy"] = self.proxy
            try:
                self._http = F.FetcherSession(**kw).__enter__()
            except TypeError:
                kw.pop("stealthy_headers", None)
                self._http = F.FetcherSession(**kw).__enter__()
        return self._http

    def stealth(self):
        if self._stealth is None:
            F = _scrapling()
            kw = {"headless": self.headless, "timeout": self.timeout * 1000, "network_idle": True,
                  "solve_cloudflare": True, "retries": 2}
            if self.profile_dir:
                kw["user_data_dir"] = self.profile_dir + "_stealth"
            if self.proxy:
                kw["proxy"] = self.proxy
            cls = getattr(F, "StealthySession", None)
            if cls is None:
                raise RuntimeError("this Scrapling has no StealthySession")
            try:
                self._stealth = cls(**kw).__enter__()
            except TypeError:
                for k in ("solve_cloudflare", "network_idle", "retries"):
                    kw.pop(k, None)
                self._stealth = cls(**kw).__enter__()
        return self._stealth

    def close(self):
        for s in (self._http, self._stealth):
            try:
                if s is not None:
                    s.__exit__(None, None, None)
            except Exception:
                pass
        self._http = self._stealth = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    # ------------------------------------------------------------ fetching
    def _pace(self):
        gap = time.time() - self._last
        if gap < self.min_gap:
            time.sleep(self.min_gap - gap)
        self._last = time.time()

    def _wrap(self, r, tier):
        try:
            body = r.body if isinstance(getattr(r, "body", None), (bytes, bytearray)) else b""
        except Exception:
            body = b""
        try:
            html = r.html_content if hasattr(r, "html_content") else (r.text or "")
        except Exception:
            html = body.decode("utf-8", "ignore") if body else ""
        return Page(getattr(r, "status", 0), getattr(r, "url", ""), html or "", body, None, tier)

    def _tier1(self, method, url, **kw):
        s = self.http()
        r = getattr(s, method)(url, **kw)
        return self._wrap(r, "scrapling-http")

    def _tier2(self, url, **kw):
        r = self.stealth().fetch(url, **{k: v for k, v in kw.items() if k in ("wait_selector", "page_action", "wait")})
        return self._wrap(r, "scrapling-stealth")

    def _tier3(self, url):
        from camoufox.sync_api import Camoufox
        opts = {"headless": self.headless}
        if self.proxy:
            opts["proxy"] = {"server": self.proxy}
        with Camoufox(**opts) as br:
            pg = br.new_page()
            resp = pg.goto(url, timeout=self.timeout * 1000)
            pg.wait_for_timeout(2500)
            return Page(resp.status if resp else 0, pg.url, pg.content(), b"", None, "camoufox")

    def get(self, url, method="get", allow_escalate=True, **kw):
        """Fetch with retries; escalate tiers on blocks. Raises Blocked / GeoBlocked."""
        last = None
        for attempt in range(1, self.tries + 1):
            self._pace()
            try:
                if self.tier == 1 or method != "get":
                    page = self._tier1(method, url, **kw)
                elif self.tier == 2:
                    page = self._tier2(url, **kw)
                else:
                    page = self._tier3(url)
            except Exception as e:
                last = e
                w = backoff(attempt)
                self.log("  fetch error (%s, tier %d) %s - retry in %ds" % (type(e).__name__, self.tier, str(e)[:60], w))
                time.sleep(w)
                if attempt >= 2 and allow_escalate and method == "get" and self.tier < 3:
                    self.tier += 1
                continue
            if is_geo(page.status, page.html):
                raise GeoBlocked("the site refuses connections from this country (HTTP %s)" % page.status)
            if is_blocked(page.status, page.html):
                last = Blocked("bot check / HTTP %s on %s" % (page.status, url[:70]))
                if allow_escalate and method == "get" and self.tier < 3:
                    self.tier += 1
                    self.log("  blocked at tier %d - escalating to %s" % (self.tier - 1,
                             {2: "Scrapling StealthyFetcher", 3: "Camoufox"}[self.tier]))
                    continue
                w = backoff(attempt, base=20)
                self.log("  blocked - cooling %ds" % w)
                time.sleep(w)
                continue
            page.sel = self.parse(page.html, page.url)
            return page
        if isinstance(last, Blocked):
            raise last
        raise Blocked("could not load %s after %d tries (%s)" % (url[:70], self.tries, str(last)[:80]))

    def post(self, url, data=None, **kw):
        return self.get(url, method="post", allow_escalate=False, data=data, **kw)

    def download(self, url, path, expect=("pdf", "tif", "jpg", "png")):
        """Save a document; refuses to save an HTML error page under a .pdf name."""
        for attempt in range(1, self.tries + 1):
            self._pace()
            try:
                r = self.http().get(url)
                body = r.body
            except Exception as e:
                time.sleep(backoff(attempt))
                continue
            kind = sniff(body)
            if kind in expect:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp = path + ".part"
                with open(tmp, "wb") as f:
                    f.write(body)
                os.replace(tmp, path)
                return True
            if is_blocked(getattr(r, "status", 0), body[:4000].decode("utf-8", "ignore")):
                time.sleep(backoff(attempt, base=20))
        return False

    # ------------------------------------------------------------ parsing
    def parse(self, html, url=""):
        from scrapling.parser import Selector
        try:
            return Selector(html or "<html></html>", url=url or "https://%s.local" % self.engine_id, adaptive=True,
                            storage_args={"storage_file": self.adaptive_db, "url": url or self.engine_id})
        except TypeError:
            return Selector(html or "<html></html>", url=url or "")

    def pick(self, page_or_html, name, selectors, required=True, min_count=1):
        """Try each selector (CSS or XPath); first that matches wins and is remembered
        (auto_save) so Scrapling's adaptive matching can relocate it after a redesign.
        Raises SiteChanged(name) instead of returning nothing when required."""
        sel = page_or_html.sel if isinstance(page_or_html, Page) else self.parse(page_or_html)
        url = page_or_html.url if isinstance(page_or_html, Page) else ""
        for s in selectors:
            try:
                res = sel.xpath(s) if s.startswith("/") or s.startswith("(") else sel.css(s, identifier=name + ":" + s, auto_save=True)
                if res and len(res) >= min_count:
                    return res
            except Exception:
                continue
        for s in selectors:   # adaptive relocation of a remembered element
            if s.startswith("/"):
                continue
            try:
                res = sel.css(s, identifier=name + ":" + s, adaptive=True)
                if res and len(res) >= min_count:
                    self.log("  layout changed for '%s' - found it again with adaptive matching" % name)
                    return res
            except Exception:
                continue
        if required:
            raise SiteChanged(name, url)
        return []


def sniff(b):
    b = b or b""
    if b[:4] == b"%PDF":
        return "pdf"
    if b[:4] in (b"II*\x00", b"MM\x00*"):
        return "tif"
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return "html" if b[:200].lstrip().lower().startswith((b"<", b"<!doctype")) else "unknown"


async def zendriver_session(profile_dir, show=False, proxy=None, start_url="about:blank"):
    """Tier 4: a real Chrome on a private profile (for logins / Akamai). Returns (browser, tab)."""
    import zendriver as zd
    args = ["--window-size=1366,900"]
    if proxy:
        args.append("--proxy-server=%s" % proxy)
    br = await zd.start(headless=not show, user_data_dir=profile_dir, browser_args=args)
    tab = await br.get(start_url)
    return br, tab
