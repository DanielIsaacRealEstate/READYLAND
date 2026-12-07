"""Cloudflare-aware session: Scrapling stealth browser solves Turnstile once,
then plain HTTP reuses the solved cookies for pages and PDFs."""
import os
import re
import time

import requests


class PortalSession:
    """One browser (persistent profile) + one requests session sharing cookies."""

    def __init__(self, profile_dir, log=print, show=False):
        self.profile_dir = profile_dir
        self.log = log
        self.show = show
        self._sess = None            # Scrapling StealthySession
        self._http = None
        self._ua = None
        self._warm_url = "https://county-taxes.net/lake/property-tax"
        os.makedirs(profile_dir, exist_ok=True)

    # -- browser side
    def _open(self):
        if self._sess is not None:
            return
        from scrapling.fetchers import StealthySession
        self._sess = StealthySession(
            headless=not self.show, timeout=120000, network_idle=True,
            solve_cloudflare=True, user_data_dir=self.profile_dir, retries=2)
        self._sess.__enter__()

    def close(self):
        if self._sess is not None:
            try:
                self._sess.__exit__(None, None, None)
            except Exception:
                pass
            self._sess = None

    def _capture(self):
        """Copy the browser cookies + UA into a requests session."""
        cks = []
        try:
            cks = self._sess.context.cookies() or []
        except Exception:
            pass
        jar = {}
        for c in cks:
            try:
                jar[c["name"]] = c["value"]
            except Exception:
                continue
        try:
            pages = self._sess.context.pages
            if pages:
                self._ua = pages[0].evaluate("navigator.userAgent")
        except Exception:
            self._ua = None
        http = requests.Session()
        http.headers.update({
            "User-Agent": self._ua or (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            "Accept": "text/html,application/xhtml+xml,application/pdf,*/*",
            "Accept-Language": "en-US,en;q=0.9",
        })
        for k, v in jar.items():
            http.cookies.set(k, v, domain=".county-taxes.net")
        self._http = http
        return http

    def warm(self, url=None):
        """Open the browser, solve Cloudflare, copy cookies. Idempotent."""
        if self._http is not None:
            return self._http
        self._open()
        try:
            self._sess.fetch(url or self._warm_url)
        except Exception as e:
            self.log("  browser warm-up: %s" % str(e)[:90])
        return self._capture()

    # -- page fetch (rendered, Cloudflare-safe)
    def page(self, url, retries=2):
        """Rendered HTML for a page (JS executed, Turnstile solved)."""
        self.warm()
        last = None
        for attempt in range(retries + 1):
            try:
                r = self._sess.fetch(url)
                html = r.html_content or ""
                if html and len(html) > 2000:
                    if "Just a moment" not in html:
                        return html
                    last = "cloudflare"
                else:
                    last = "empty page"
            except Exception as e:
                last = str(e)[:120]
            time.sleep(2 + attempt * 2)
        raise RuntimeError("page fetch failed (%s)" % last)

    # -- direct HTTP with the solved cookies (fast path, also for PDFs)
    def get(self, url, timeout=60, retries=2):
        http = self.warm()
        last = None
        for attempt in range(retries + 1):
            try:
                r = http.get(url, timeout=timeout, allow_redirects=True)
                if r.status_code == 200:
                    return r
                last = "HTTP %s" % r.status_code
                if r.status_code in (403, 429, 503):
                    # Cloudflare cookie expired -> re-warm once
                    self._http = None
                    self.close()
                    self.warm()
                    http = self._http
            except Exception as e:
                last = str(e)[:120]
            time.sleep(2 + attempt * 3)
        raise RuntimeError("GET failed (%s)" % last)

    def download(self, url, dest, timeout=120):
        """Save a PDF (or any binary) to dest atomically. Returns bytes written."""
        r = self.get(url, timeout=timeout, retries=1)
        body = r.content or b""
        if not body:
            raise RuntimeError("empty download")
        if body[:4] != b"%PDF" and dest.lower().endswith(".pdf"):
            head = body[:400].decode("utf-8", "replace")
            if "<html" in head.lower():
                raise RuntimeError("portal returned a page, not a PDF")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        with open(tmp, "wb") as f:
            f.write(body)
        os.replace(tmp, dest)
        return len(body)


def looks_like_account(html):
    return bool(re.search(r"Account\s*#", html or "")) and "Account history" in (html or "")
