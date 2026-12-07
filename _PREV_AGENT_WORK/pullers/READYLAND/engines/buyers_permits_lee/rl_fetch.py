"""READYLAND fetch layer for the buyer engines - Scrapling first.

Order of preference:
  1. core.fetch (shared READYLAND layer) when it exists and exposes http_session()/browser_run()
  2. Scrapling (this file):  FetcherSession (curl_cffi, Chrome TLS impersonation) for normal HTTP,
     StealthyFetcher (or DynamicFetcher on Scrapling builds that ship it) for Cloudflare / JS portals.
  3. Last resort: plain curl_cffi / camoufox, logged as a fallback.
Read-only: GET/POST for search + export only. Never logs request bodies or credentials.
"""
import logging, time

logging.getLogger("scrapling").setLevel(logging.WARNING)
BACKEND = "scrapling"


def _quiet():
    for n in list(logging.root.manager.loggerDict):
        if n.startswith("scrapling"): logging.getLogger(n).setLevel(logging.WARNING)
    logging.getLogger("scrapling").setLevel(logging.WARNING)


class Blocked(Exception):
    """403/429/bot wall after retries -> engine maps to exit 2."""


class _Resp:
    __slots__ = ("status_code", "content", "url", "encoding")

    def __init__(self, status, content, url, encoding="utf-8"):
        self.status_code, self.content, self.url, self.encoding = status, content or b"", str(url), encoding or "utf-8"

    def json(self):
        import json as _j
        return _j.loads(self.text)

    @property
    def text(self):
        return self.content.decode(self.encoding, "replace")


class HttpSession:
    """Cookie-keeping session. get()/post() return an object with status_code/text/content/url."""

    def __init__(self, proxy=None, timeout=60, retries=2, log=None, backoff=True):
        self.proxy, self.timeout, self.retries, self.log = proxy, timeout, retries, (log or (lambda m: None))
        self.backend = BACKEND; self.backoff = backoff
        try:
            from scrapling.fetchers import FetcherSession
            self._cm = FetcherSession(impersonate="chrome", timeout=timeout, retries=1, retry_delay=1,
                                      proxy=proxy or None, stealthy_headers=True, follow_redirects=True)
            self._s = self._cm.__enter__()
            self.backend = "scrapling.FetcherSession"
            _quiet()
        except Exception as e:  # Scrapling missing/broken -> curl_cffi, then requests
            self._cm = None
            try:
                from curl_cffi import requests as rq
                self._s = rq.Session(impersonate="chrome"); self.backend = "curl_cffi (fallback: %s)" % str(e)[:60]
            except Exception:
                import requests as rq
                self._s = rq.Session(); self._s.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36"
                self.backend = "requests (fallback)"
            if self.proxy and hasattr(self._s, "proxies"):
                self._s.proxies = {"http": proxy, "https": proxy}

    def _do(self, method, url, **kw):
        kw.setdefault("timeout", self.timeout)
        last = None
        for attempt in range(1, self.retries + 2):
            try:
                r = getattr(self._s, method)(url, **kw)
                if self._cm is not None:
                    st, body, u, enc = r.status, r.body, r.url, r.encoding
                else:
                    st, body, u, enc = r.status_code, r.content, r.url, getattr(r, "encoding", "utf-8")
                if st in (403, 429, 503):
                    last = Blocked("HTTP %s from %s" % (st, url.split("?")[0]))
                    if not self.backoff: raise last
                    time.sleep(min(60, 5 * attempt * attempt)); continue
                return _Resp(st, body, u, enc)
            except Blocked:
                raise
            except Exception as e:  # network drop / timeout -> back off and retry
                last = e
                if attempt <= self.retries:
                    self.log("  network problem (%s) - retry %d/%d" % (str(e)[:70], attempt, self.retries)); time.sleep(4 * attempt)
        raise last

    def get(self, url, **kw): return self._do("get", url, **kw)

    def post(self, url, data=None, **kw): return self._do("post", url, data=data, **kw)

    def __del__(self):
        self.close()

    def close(self):
        try:
            if self._cm is not None: self._cm.__exit__(None, None, None); self._cm = None
        except Exception:
            pass


def browser_run(url, action, headless=True, proxy=None, timeout=120000, solve_cloudflare=True, log=None):
    """Open url in a stealth browser (Cloudflare solved by Scrapling), then run action(page) and return its result.
    action gets a Playwright-compatible page (fill/click/select_option/expect_download...)."""
    log = log or (lambda m: None)
    box = {}

    def pa(page):
        box["v"] = action(page)
        return page
    errs = []
    try:
        try:
            from scrapling.fetchers import DynamicFetcher as _F  # older/newer builds
            kind = "DynamicFetcher"
            if solve_cloudflare: raise ImportError
        except ImportError:
            from scrapling.fetchers import StealthyFetcher as _F
            kind = "StealthyFetcher"
        _quiet(); logging.getLogger("scrapling").setLevel(logging.CRITICAL)  # benign 'body not available' after downloads
        kw = dict(headless=headless, network_idle=True, timeout=timeout, page_action=pa)
        if kind == "StealthyFetcher": kw["solve_cloudflare"] = solve_cloudflare
        if proxy: kw["proxy"] = proxy
        _F.fetch(url, **kw)
        if "v" in box: return box["v"]
        errs.append("%s returned without running the page action" % kind)
    except Exception as e:
        errs.append("scrapling: %s" % str(e)[:200])
    log("  Scrapling browser failed (%s) - trying camoufox fallback" % errs[-1][:120])
    try:
        from camoufox.sync_api import Camoufox
        with Camoufox(headless=headless, i_know_what_im_doing=True, proxy=({"server": proxy} if proxy else None)) as br:
            pg = br.new_page(); pg.goto(url, timeout=timeout); time.sleep(5)
            return action(pg)
    except Exception as e:
        errs.append("camoufox: %s" % str(e)[:200])
    raise Blocked(" | ".join(errs))


def http_session(**kw): return HttpSession(**kw)


try:  # prefer the shared core layer when the core owner ships it
    import core.fetch as _core  # noqa
    if hasattr(_core, "http_session") and hasattr(_core, "browser_run"):
        http_session, browser_run = _core.http_session, _core.browser_run  # noqa: F811
        Blocked = getattr(_core, "Blocked", Blocked)  # noqa: F811
        BACKEND = "core.fetch"
except Exception:
    pass
