"""Online enrichment through Scrapling (read-only GET/search only).

fetch() uses the shared READYLAND core fetch layer when it exists (core.fetch),
otherwise Scrapling directly: fast Fetcher (curl_cffi browser impersonation) first,
then StealthyFetcher (Camoufox + Cloudflare solve) when the page is a bot wall.
Every call is time-boxed, cached on disk and never raises: on a block it returns
a Page with blocked=True so the engine logs it and moves on.
"""
import hashlib, json, os, re, time, urllib.parse

CACHE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "READYLAND", "web_cache")
BLOCK_MARKERS = ("Attention Required! | Cloudflare", "Sorry, you have been blocked", "Just a moment...",
                 "Enable JavaScript and cookies to continue", "Access denied", "Please complete the following challenge",
                 "px-captcha", "Request unsuccessful. Incapsula")
PHONE = re.compile(r"\(?\b([2-9]\d{2})\)?[\s.\-]{0,2}([2-9]\d{2})[\s.\-]([0-9]{4})\b")


class Page:
    def __init__(self, url, status=0, text="", html="", blocked=False, error="", via=""):
        self.url, self.status, self.text, self.html = url, status, text, html
        self.blocked, self.error, self.via = blocked, error, via

    @property
    def ok(self):
        return self.status == 200 and not self.blocked and bool(self.text)


def _is_block(status, text):
    return status in (403, 429, 503) or any(m in (text or "")[:4000] for m in BLOCK_MARKERS)


def _cache_get(url, max_age_h):
    p = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest() + ".json")
    if os.path.exists(p) and time.time() - os.path.getmtime(p) < max_age_h * 3600:
        try:
            d = json.load(open(p, encoding="utf-8"))
            return Page(url, d["status"], d["text"], d.get("html", ""), False, "", "cache")
        except Exception:
            return None
    return None


def _cache_put(pg):
    try:
        os.makedirs(CACHE, exist_ok=True)
        p = os.path.join(CACHE, hashlib.sha1(pg.url.encode()).hexdigest() + ".json")
        json.dump({"status": pg.status, "text": pg.text, "html": pg.html[:400000]}, open(p, "w", encoding="utf-8"))
    except Exception:
        pass


def fetch(url, proxy=None, stealth_ok=True, timeout=30, cache_hours=72, log=None):
    log = log or (lambda m: None)
    c = _cache_get(url, cache_hours)
    if c:
        return c
    # 1) shared core layer (if the launcher team ships core/fetch.py)
    try:
        from core import fetch as corefetch  # type: ignore
        fn = getattr(corefetch, "fetch", None) or getattr(corefetch, "get", None)
        if fn:
            r = fn(url, proxy=proxy, stealth=stealth_ok)
            status = getattr(r, "status", None) or (r.get("status") if isinstance(r, dict) else 0)
            html = getattr(r, "html", None) or (r.get("html") if isinstance(r, dict) else "") or str(getattr(r, "body", ""))
            text = getattr(r, "text", None) or (r.get("text") if isinstance(r, dict) else "") or re.sub(r"<[^>]+>", " ", html)
            pg = Page(url, int(status or 0), text, html, _is_block(status, text), "", "core.fetch")
            if pg.ok:
                _cache_put(pg)
            return pg
    except ImportError:
        pass
    except Exception as e:
        log(f"   core.fetch failed ({str(e)[:80]}), using Scrapling directly")
    # 2) Scrapling fast fetcher
    pg = Page(url, error="not fetched")
    try:
        from scrapling.fetchers import Fetcher
        kw = {"impersonate": "chrome", "timeout": timeout, "follow_redirects": True, "stealthy_headers": True}
        if proxy:
            kw["proxy"] = proxy
        r = Fetcher.get(url, **kw)
        text = r.get_all_text(ignore_tags=("script", "style"))
        pg = Page(url, r.status, str(text), r.html_content if hasattr(r, "html_content") else str(r.body), False, "", "scrapling.Fetcher")
        pg.blocked = _is_block(r.status, pg.text)
    except Exception as e:
        pg = Page(url, 0, "", "", False, f"network: {str(e)[:120]}", "scrapling.Fetcher")
    # 3) Scrapling stealth browser (Camoufox) for bot walls
    if (pg.blocked or pg.status in (0, 202)) and stealth_ok:
        try:
            from scrapling.fetchers import StealthyFetcher
            kw = {"headless": True, "solve_cloudflare": True, "timeout": max(timeout, 60) * 1000, "network_idle": True}
            if proxy:
                kw["proxy"] = proxy
            r = StealthyFetcher.fetch(url, **kw)
            text = str(r.get_all_text(ignore_tags=("script", "style")))
            pg = Page(url, r.status, text, r.html_content if hasattr(r, "html_content") else str(r.body),
                      _is_block(r.status, text), "", "scrapling.StealthyFetcher")
        except Exception as e:
            pg.error = (pg.error + f" | stealth: {str(e)[:120]}").strip(" |")
    if pg.ok:
        _cache_put(pg)
    return pg


# ---------------------------------------------------------------- lookups
def sunbiz_officer(name, **kw):
    """Florida companies where this person is an officer / registered agent (LAST FIRST)."""
    q = urllib.parse.quote(name.upper())
    url = f"https://search.sunbiz.org/Inquiry/CorporationSearch/SearchResults?inquiryType=OfficerRegisteredAgentName&searchTerm={q}"
    pg = fetch(url, **kw)
    out = []
    if pg.ok:
        for m in re.finditer(r'<td[^>]*>\s*<a href="(/Inquiry/CorporationSearch/SearchResultDetail[^"]+)"[^>]*>([^<]+)</a>\s*</td>\s*<td[^>]*>([^<]*)</td>\s*<td[^>]*>([^<]*)</td>\s*<td[^>]*>([^<]*)</td>', pg.html):
            out.append({"officer": m.group(2).strip(), "entity": m.group(3).strip(), "doc_number": m.group(4).strip(),
                        "status": m.group(5).strip(), "url": "https://search.sunbiz.org" + m.group(1).replace("&amp;", "&")})
    return pg, out


def people_search(first, last, city="", state="FL", **kw):
    """FastPeopleSearch then TruePeopleSearch by name + city. Needs a US home/ISP proxy from abroad."""
    results, pages = [], []
    slug = f"{first}-{last}".lower().replace(" ", "-")
    loc = f"_{city.lower().replace(' ', '-')}-{state.lower()}" if city else f"_{state.lower()}"
    urls = [f"https://www.fastpeoplesearch.com/name/{slug}{loc}",
            "https://www.truepeoplesearch.com/results?" + urllib.parse.urlencode({"name": f"{first} {last}", "citystatezip": f"{city}, {state}".strip(", ")})]
    for u in urls:
        pg = fetch(u, **kw)
        pages.append(pg)
        if pg.ok:
            for m in PHONE.finditer(pg.text):
                p = f"({m.group(1)}) {m.group(2)}-{m.group(3)}"
                if p not in results:
                    results.append(p)
            if results:
                break
    return pages, results[:8]


def obituary_survivors(decedent, city="", state="FL", **kw):
    """Legacy.com name search -> obituary text -> 'survived by' sentence (heir names + their cities)."""
    parts = re.sub(r"[^A-Za-z ]", " ", decedent).split()
    if len(parts) < 2:
        return None, ""
    first, last = parts[0].lower(), parts[-1].lower()
    url = f"https://www.legacy.com/us/obituaries/name/{first}-{last}-obituary"
    pg = fetch(url, **kw)
    if not pg.ok:
        return pg, ""
    m = re.search(r"(?:survived by|survivors include|leaves behind|is survived)([^.]{10,600}\.)", pg.text, re.I)
    return pg, (m.group(0).strip() if m else "")
