"""Two transports with one interface.

HttpT    - Scrapling FetcherSession (curl_cffi Chrome TLS fingerprint) taken from core.fetch.Fetch,
           i.e. the shared READYLAND Scrapling layer. Used for portals with no bot wall.
BrowserT - real Chrome (zendriver, core.fetch.zendriver_session) for Akamai / Cloudflare /
           reCAPTCHA portals. Every request runs *inside the page* (fetch()), so the
           portal's own cookies and sensor data ride along. HTML is still parsed with
           Scrapling (core.fetch.Fetch.parse).
"""
import asyncio, base64, json, os, random, re, time, urllib.parse

from core.safety import Blocked, GeoBlocked, backoff

AKAMAI = ("Access Denied", "errors.edgesuite.net", "Challenge Validation", "Pardon Our Interruption")
CLOUDFLARE = ("Just a moment...", "cf-chl", "Attention Required! | Cloudflare")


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
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return "html" if b[:300].lstrip()[:1] in (b"<", b"{", b"[") else "unknown"


def wall(text):
    t = (text or "")[:6000]
    if any(m in t for m in AKAMAI):
        return "akamai"
    if any(m in t for m in CLOUDFLARE):
        return "cloudflare"
    return None


class DocNotReleased(Exception):
    """The clerk has the image but has not released it for public viewing.
    Permanent for that document - retrying it will never help."""


class Resp:
    def __init__(self, status, body, url="", ctype=""):
        self.status, self.body, self.url, self.ctype = status, body or b"", url, ctype or ""

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.text)


class HttpT:
    kind = "http"

    def __init__(self, job, log, min_gap=0.8):
        self.fx = job.fetcher()          # core.fetch.Fetch -> Scrapling
        self.log = log
        self.min_gap = min_gap
        self._last = 0.0

    async def open(self, home=None):
        if home:
            await self.request("GET", home)

    async def close(self):
        try:
            self.fx.close()
        except Exception:
            pass

    def parse(self, html, url=""):
        return self.fx.parse(html, url)

    def _once(self, method, url, data, headers):
        gap = time.time() - self._last
        if gap < self.min_gap:
            time.sleep(self.min_gap - gap + random.random() * 0.4)
        self._last = time.time()
        s = self.fx.http()               # Scrapling FetcherSession
        kw = {"headers": headers} if headers else {}
        if method == "GET":
            r = s.get(url, **kw)
        else:
            r = s.post(url, data=data or {}, **kw)
        body = r.body if isinstance(r.body, (bytes, bytearray)) else (r.body or "").encode()
        ct = ""
        try:
            ct = (r.headers or {}).get("content-type", "") or (r.headers or {}).get("Content-Type", "")
        except Exception:
            pass
        return Resp(r.status, bytes(body), str(getattr(r, "url", url)), ct)

    async def request(self, method, url, data=None, headers=None, tries=4, expect=None):
        last = None
        for i in range(1, tries + 1):
            try:
                r = await asyncio.to_thread(self._once, method, url, data, headers)
            except Exception as e:
                last = e
                w = backoff(i, 3, 60)
                self.log("  network problem (%s) - retry %d/%d in %ds" % (str(e)[:70], i, tries, w))
                await asyncio.sleep(w)
                continue
            w_ = wall(r.text[:6000]) if sniff(r.body[:300]) in ("html", "unknown") else None
            if r.status in (403, 429, 503) or w_:
                if r.status == 451:
                    raise GeoBlocked("site refuses this country")
                last = Blocked("the county site answered HTTP %s %s" % (r.status, w_ or ""))
                w = backoff(i, 20, 240)
                self.log("  site is pushing back (HTTP %s%s) - cooling %ds" % (r.status, " " + w_ if w_ else "", w))
                await asyncio.sleep(w)
                continue
            if r.status >= 500:
                last = RuntimeError("HTTP %s" % r.status)
                await asyncio.sleep(backoff(i, 4, 60))
                continue
            return r
        if isinstance(last, Blocked):
            raise last
        raise ConnectionError("could not reach %s (%s)" % (url[:80], str(last)[:100]))


FETCH_JS = r"""(() => {
  window.__rl = window.__rl || {};
  const id = %(id)s; window.__rl[id] = null;
  const opt = {method: %(method)s, credentials: 'include', headers: {'X-Requested-With': 'XMLHttpRequest'}};
  const body = %(body)s;
  if (body !== null) { opt.body = body; opt.headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8'; }
  fetch(%(url)s, opt).then(async r => {
      const buf = new Uint8Array(await r.arrayBuffer());
      let s = ''; const CH = 0x8000;
      for (let i = 0; i < buf.length; i += CH) s += String.fromCharCode.apply(null, buf.subarray(i, i + CH));
      window.__rl[id] = JSON.stringify({status: r.status, url: r.url, ct: r.headers.get('content-type') || '', b64: btoa(s)});
  }).catch(e => { window.__rl[id] = JSON.stringify({status: 0, err: String(e)}); });
  return 'started';
})()"""


class BrowserT:
    kind = "browser"

    def __init__(self, job, log, show=False, min_gap=1.2):
        self.job, self.log, self.show, self.min_gap = job, log, show, min_gap
        self.br = self.tab = None
        self._n = 0
        self._last = 0.0
        from core.fetch import Fetch
        self._fx = Fetch(job)

    def parse(self, html, url=""):
        return self._fx.parse(html, url)

    async def open(self, home=None):
        from core.fetch import zendriver_session
        prof = self.job.profile() or os.path.join(os.environ.get("LOCALAPPDATA", "."), "READYLAND", "profiles", self.job.d.get("engine", "or"))
        os.makedirs(prof, exist_ok=True)
        try:
            from core.profiles import kill_profile_browsers
            kill_profile_browsers(prof)
        except Exception:
            pass
        self.br, self.tab = await zendriver_session(prof, self.show, self.job.d.get("proxy"), home or "about:blank")
        await self.tab.sleep(3)

    async def close(self):
        try:
            if self.br:
                await self.br.stop()
        except Exception:
            pass
        self.br = None

    async def human(self, n=6):
        for _ in range(n):
            x, y = random.randint(150, 1000), random.randint(150, 650)
            try:
                await self.tab.mouse_move(x, y, steps=random.randint(8, 18))
            except TypeError:
                await self.tab.mouse_move(x, y)
            except Exception:
                pass
            await self.tab.sleep(random.uniform(0.15, 0.5))

    async def goto(self, url, wait=3, wall_wait=120):
        self.tab = await self.br.get(url)
        await self.tab.sleep(wait)
        return await self.wait_wall(wall_wait)

    async def html(self):
        return await self.tab.get_content()

    async def wait_wall(self, seconds=120):
        """Wait out Akamai 'Challenge Validation' / Cloudflare 'Just a moment' interstitials."""
        t0 = time.time()
        h = await self.html()
        said = False
        while wall(h) and time.time() - t0 < seconds:
            if not said:
                self.log("  bot check on screen (%s) - letting it clear..." % wall(h))
                said = True
            await self.human(3)
            await self.tab.sleep(4)
            h = await self.html()
        if wall(h):
            raise Blocked("the county site kept showing a bot check (%s) for %ds" % (wall(h), seconds))
        return h

    async def eval(self, js, timeout=60):
        return await asyncio.wait_for(self.tab.evaluate(js), timeout)

    async def eval_async(self, js_promise_expr, timeout=90):
        """Run a JS expression that returns a Promise of a string; poll for the result."""
        self._n += 1
        key = "k%d" % self._n
        start = "(()=>{window.__rlx=window.__rlx||{};window.__rlx['%s']=null;Promise.resolve().then(()=>(%s)).then(v=>{window.__rlx['%s']=JSON.stringify({ok:1,v:v});}).catch(e=>{window.__rlx['%s']=JSON.stringify({ok:0,e:String(e)});});return 1;})()" % (key, js_promise_expr, key, key)
        await self.eval(start)
        t0 = time.time()
        while time.time() - t0 < timeout:
            await self.tab.sleep(0.4)
            v = await self.eval("window.__rlx && window.__rlx['%s']" % key)
            if v:
                d = json.loads(v)
                await self.eval("delete window.__rlx['%s']" % key)
                if not d.get("ok"):
                    raise RuntimeError("page script failed: %s" % d.get("e", "")[:150])
                return d.get("v")
        raise TimeoutError("page script timed out after %ds" % timeout)

    async def request(self, method, url, data=None, headers=None, tries=4, expect=None, timeout=120):
        last = None
        for i in range(1, tries + 1):
            gap = time.time() - self._last
            if gap < self.min_gap:
                await asyncio.sleep(self.min_gap - gap + random.random() * 0.5)
            self._last = time.time()
            self._n += 1
            body = None
            if data is not None:
                body = urllib.parse.urlencode(data, doseq=True) if isinstance(data, dict) else str(data)
            js = FETCH_JS % {"id": json.dumps("r%d" % self._n), "method": json.dumps(method),
                             "body": json.dumps(body), "url": json.dumps(url)}
            try:
                await self.eval(js)
                t0, raw = time.time(), None
                while time.time() - t0 < timeout:
                    await self.tab.sleep(0.35)
                    raw = await self.eval("window.__rl && window.__rl['r%d']" % self._n)
                    if raw:
                        break
                await self.eval("delete window.__rl['r%d']" % self._n)
                if not raw:
                    raise TimeoutError("no answer in %ds" % timeout)
                d = json.loads(raw)
                if d.get("status", 0) == 0:
                    raise ConnectionError(d.get("err", "fetch failed"))
                r = Resp(d["status"], base64.b64decode(d.get("b64", "")), d.get("url", url), d.get("ct", ""))
            except Exception as e:
                last = e
                w = backoff(i, 3, 60)
                self.log("  page request problem (%s) - retry %d/%d in %ds" % (str(e)[:70], i, tries, w))
                await asyncio.sleep(w)
                continue
            w_ = wall(r.text[:6000]) if sniff(r.body[:300]) in ("html", "unknown") else None
            if r.status in (403, 429, 503) or w_:
                last = Blocked("HTTP %s %s" % (r.status, w_ or ""))
                w = backoff(i, 25, 240)
                self.log("  site is pushing back (HTTP %s %s) - cooling %ds" % (r.status, w_ or "", w))
                await asyncio.sleep(w)
                try:
                    await self.wait_wall(60)
                except Exception:
                    pass
                continue
            return r
        if isinstance(last, Blocked):
            raise last
        raise ConnectionError("could not reach %s (%s)" % (url[:80], str(last)[:100]))
