"""Pull every FILED probate case in a date range from Lee County's Matrix portal
and save the documents per lead.

    python lee_matrix_pull.py --from 11/01/2026 --to 11/30/2026 [--out "D:\\LEE PROBATE"]

What it does
  1. Chrome (zendriver) logs in with human-like input - Akamai denies scripted
     POSTs otherwise; mouse movement + real keystrokes are what make it pass.
  2. Runs the portal's public "Date and Case Type" search with Probate checked.
  3. Walks the result pages, opens each case, reads the decedent/party names and
     the document list, and saves every document under
        <out>\\leads\\<from>_to_<to>\\<PARTY NAME>\\<case-number>__<doc-name>.pdf
     One folder per date range, so two ranges never mix.
  4. Writes cases.json + run.log inside that same range folder, so a re-run of the
     same range resumes instead of redoing, and a different range starts clean.

Every network step is spaced out and retried with backoff: the site answers a burst
of requests with an Akamai "Access Denied" page, then recovers after a pause.
"""
import argparse, asyncio, base64, json, os, re, sys, time

import zendriver as zd

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HERE, "mx_creds.json")
BASE = "https://matrix.leeclerk.org"
BLOCK = ("Access Denied", "errors.edgesuite.net", "Challenge Validation")
DEFAULT_OUT = os.path.join(os.path.expanduser("~"), "Desktop", "LEE PROBATE")


# ----------------------------------------------------------------------------- io
def log(msg, out):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "run.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def safe(name, n=90):
    s = re.sub(r"[^A-Za-z0-9]+", "_", (name or "").upper()).strip("_")
    return s[:n] or "UNKNOWN"


def blocked(html):
    return any(b in (html or "") for b in BLOCK)


def plain(html):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html or "", flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------- navigation
async def get(page, url, out, tries=5, base_wait=45):
    """Fetch a page, waiting out Akamai denials instead of failing."""
    html = ""
    for i in range(1, tries + 1):
        try:
            await page.get(url)
            await page.sleep(3)
            html = await page.get_content()
        except Exception as e:
            html = ""
            log(f"  nav error ({i}/{tries}) {url[:60]}: {str(e)[:60]}", out)
        if html and not blocked(html):
            return html
        wait = base_wait * i
        log(f"  blocked ({i}/{tries}) on {url[:70]}; cooling {wait}s", out)
        await page.sleep(wait)
    return html


def scrub_akamai(profile_dir):
    """Drop the Akamai sensor cookies from a saved profile.

    A stale `_abck` (value ending ~-1) makes the site deny even the login page,
    but the ASP.NET auth cookie is worth keeping: with it the run needs no login
    POST at all. Chrome must be closed when this runs.
    """
    import sqlite3
    db = os.path.join(profile_dir, "Default", "Network", "Cookies")
    if not os.path.exists(db):
        return 0
    try:
        con = sqlite3.connect(db)
        cur = con.execute(
            "DELETE FROM cookies WHERE name IN ('_abck','bm_sz','ak_bmsc','sec_cpt',"
            "'akavpau_www','bm_mi','bm_sv') AND host_key LIKE '%leeclerk%'")
        con.commit()
        n = cur.rowcount
        con.close()
        return n
    except Exception:
        return 0


async def human(page, out=None):
    for x, y in [(320, 210), (520, 330), (430, 270), (610, 410)]:
        try:
            await page.mouse_move(x, y, steps=12)
        except TypeError:
            await page.mouse_move(x, y)
        await page.sleep(0.35)
    try:
        await page.scroll_down(250)
        await page.sleep(0.8)
        await page.scroll_up(180)
    except Exception:
        pass


async def login(page, creds, out, manual=False):
    html = await page.get_content()
    if "Log off" in html:
        log("already signed in", out)
        return True
    if 'id="Email"' not in html:
        # Only navigate when the form is not already on screen: the login path
        # tolerates one page load, not a burst of them.
        html = await get(page, BASE + "/Account/Login", out)
    if blocked(html):
        log("login page blocked after retries", out)
        return False
    await page.sleep(3)
    await human(page, out)
    try:
        e = await page.find("#Email", timeout=20)
        await e.click(); await page.sleep(0.4); await e.send_keys(creds["email"])
        p = await page.find("#Password", timeout=20)
        await p.click(); await page.sleep(0.3); await p.send_keys(creds["password"])
        await page.sleep(1.0)
        b = await page.find("#loginButton", timeout=20)
        await b.click()
    except Exception as ex:
        # The form never rendered: the site served a block page instead.
        log(f"  login form never appeared ({str(ex)[:50]}) - the site is refusing", out)
        return False
    await page.sleep(9)
    html = await page.get_content()
    ok = "Log off" in html
    log(f"login {'ok' if ok else 'FAILED'} ({page.url})", out)
    if not ok:
        # Say WHY in plain words (never the credentials): the site's own message,
        # or that a bot-check page answered instead of the login form.
        msg = ""
        for pat in (r'validation-summary-errors[^>]*>(.*?)</div>', r'class="text-danger[^"]*"[^>]*>([^<]{4,200})<',
                    r'class="alert[^"]*"[^>]*>(.*?)</div>'):
            m = re.search(pat, html or "", re.S | re.I)
            if m:
                msg = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1))).strip()
                if msg:
                    break
        if blocked(html):
            msg = "the site answered with a bot-check page (Akamai) instead of signing in"
        if msg:
            log("  site says: " + msg[:160], out)
    if ok or not manual:
        return ok
    # Akamai sometimes refuses the scripted POST even though the page and the
    # credentials are fine. With a visible window the run waits for a human
    # click and then carries on by itself.
    log("  finish the sign-in in the window - waiting up to 10 minutes", out)
    for i in range(120):
        await page.sleep(5)
        if "Log off" in (await page.get_content()):
            log("  signed in by hand - carrying on", out)
            return True
    return False


# ----------------------------------------------------------------------- search
SEARCH_JS = """(() => {
  const set = (id, v) => { const e = document.getElementById(id); if (!e) return false;
    e.value = v; e.dispatchEvent(new Event('change', {bubbles:true})); return true; };
  if (!set('byDateAndCaseType_DateFrom', %s)) return 'no-date-field';
  set('byDateAndCaseType_DateTo', %s);
  let hit = 0;
  const seen = [];
  document.querySelectorAll('input[id$="__CaseTypeChecked"]').forEach(cb => {
    const m = cb.id.match(/CaseTypes_(\\d+)__/); if (!m) return;
    const d = document.getElementById('byDateAndCaseType_CaseTypes_' + m[1] + '__Description');
    const desc = (d && d.value || '').trim();
    const isP = desc.toLowerCase() === 'probate';   // exactly Probate, nothing else
    cb.checked = !!isP; if (isP) { hit++; seen.push(desc); }
  });
  return 'probate-boxes:' + hit + ' [' + seen.join(',') + ']';
})()"""


SEARCH_SUBMIT_JS = '''(() => {
  const f = [...document.querySelectorAll('form')].find(x => x.action.indexOf('SearchByDateAndCaseType') >= 0);
  if (!f) return '404###no search form';
  const setDate = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };
  setDate('byDateAndCaseType_DateFrom', %s);
  setDate('byDateAndCaseType_DateTo', %s);
  [...document.querySelectorAll('input')].filter(i => /__CaseTypeChecked$/.test(i.id)).forEach(cb => {
    const m = cb.id.match(/CaseTypes_(\\d+)__/);
    const d = m ? document.getElementById('byDateAndCaseType_CaseTypes_' + m[1] + '__Description') : null;
    cb.checked = !!(d && (d.value || '').trim().toLowerCase() === 'probate');
  });
  // One value per field. FormData sends the checkbox pairs (hidden false +
  // checked true) as duplicates and the action errors out on them.
  const tok = f.querySelector('input[name=__RequestVerificationToken]');
  const body = new URLSearchParams();
  body.set('__RequestVerificationToken', tok ? tok.value : '');
  body.set('byDateAndCaseType.DateFrom', document.getElementById('byDateAndCaseType_DateFrom').value);
  body.set('byDateAndCaseType.DateTo', document.getElementById('byDateAndCaseType_DateTo').value);
  [...document.querySelectorAll('input[type=checkbox]')].forEach(cb => {
    const m = cb.id.match(/CaseTypes_(\\d+)__/);
    if (!m) return;
    const i = m[1];
    const desc = (document.getElementById('byDateAndCaseType_CaseTypes_' + i + '__Description') || {}).value || '';
    const grp = (document.getElementById('byDateAndCaseType_CaseTypes_' + i + '__CaseGroupId') || {}).value || '';
    body.set('byDateAndCaseType.CaseTypes[' + i + '].CaseTypeChecked', desc.trim().toLowerCase() === 'probate' ? 'true' : 'false');
    body.set('byDateAndCaseType.CaseTypes[' + i + '].CaseGroupId', grp);
    body.set('byDateAndCaseType.CaseTypes[' + i + '].Description', desc);
  });
  body.set('searchButton', 'SearchByDateAndCaseType');
  // Fire the POST, park the answer on window, return immediately: the driver
  // cannot await a promise, and a synchronous XHR upsets the CDP connection.
  window.__mxBody = body.toString();
  window.__mxResult = '';
  fetch(f.action, {method: 'POST', body: body.toString(), credentials: 'include'})
    .then(r => r.text().then(t => { window.__mxResult = r.status + '###' + t; }))
    .catch(e => { window.__mxResult = 'ERR###' + e; });
  return 'started';
})()'''


CLICK_JS = '''(() => {
  const $ = window.jQuery;
  const set = (id, v) => { const e = document.getElementById(id); if (!e) return;
    e.value = v; if ($) $(e).trigger('change').trigger('blur'); };
  set('byDateAndCaseType_DateFrom', %s);
  set('byDateAndCaseType_DateTo', %s);
  [...document.querySelectorAll('input[type=checkbox]')].forEach(cb => {
    const m = cb.id.match(/CaseTypes_(\\d+)__/); if (!m) return;
    const d = document.getElementById('byDateAndCaseType_CaseTypes_' + m[1] + '__Description');
    cb.checked = !!(d && (d.value || '').trim().toLowerCase() === 'probate');
    if ($) $(cb).trigger('change');
  });
  const f = [...document.querySelectorAll('form')].find(x => x.action.indexOf('SearchByDateAndCaseType') >= 0);
  if (f && $ && $.fn && $.fn.valid) { try { $(f).valid(); } catch (e) {} }
  const b = f ? f.querySelector('button[name=searchButton]') : null;
  if (!b) return 'no-button';
  b.click();
  return 'clicked';
})()'''


OPEN_CASE_JS = '''(() => {
  window.__mxCase = '';
  fetch('/Case/ViewCase', {method: 'POST', credentials: 'include',
      headers: {'Content-Type': 'application/x-www-form-urlencoded'},
      body: 'CaseIDSelected=' + encodeURIComponent('%s')})
    .then(r => r.text().then(t => { window.__mxCase = r.status + '###' + t; }))
    .catch(e => { window.__mxCase = 'ERR###' + e; });
  return 'started';
})()'''


async def open_case(page, cid, out):
    """The case page: the row's link posts CaseIDSelected to /Case/ViewCase."""
    try:
        await page.evaluate(OPEN_CASE_JS % cid)
    except Exception:
        return ""
    raw = ""
    for _ in range(40):          # poll fast: the POST usually answers in <1s
        await page.sleep(0.3)
        try:
            raw = str(await page.evaluate("window.__mxCase") or "")
        except Exception:
            return ""
        if raw and raw != "None":
            break
    head, _, resp = raw.partition("###")
    snippet = resp[:70].replace("\n", " ")
    log("  case page %s len=%d head=%r" % (head.strip()[:20], len(resp), snippet), out)
    return resp


async def run_search_click(page, dfrom, dto, out):
    res = str(await page.evaluate(CLICK_JS % (json.dumps(dfrom), json.dumps(dto))) or "")
    log(f"  submit by click: {res}", out)
    for _ in range(8):
        await page.sleep(3)
        html = await page.get_content()
        if "SearchByDateAndCaseType" in html and ("<table" in html.lower()) and "Error Encountered" not in html:
            return html
        if "Error Encountered" in html:
            return html
    return await page.get_content()


async def run_search(page, dfrom, dto, out):
    html = await get(page, BASE + "/", out)
    if blocked(html):
        return None
    await page.sleep(4)
    await human(page, out)
    for attempt in range(1, 4):
        clicked = await run_search_click(page, dfrom, dto, out)
        if "<table" in clicked.lower() and "Error Encountered" not in clicked:
            return clicked
        log(f"  attempt {attempt}: no grid yet, reloading", out)
        await page.get(BASE + "/")
        await page.sleep(15)
    log("  click path produced no grid; trying a direct POST", out)
    await page.get(BASE + "/")
    await page.sleep(4)
    log("  " + str(await page.evaluate(SEARCH_JS % (json.dumps(dfrom), json.dumps(dto)))), out)
    await page.sleep(1)
    js = SEARCH_SUBMIT_JS % (json.dumps(dfrom), json.dumps(dto))
    await page.evaluate(js)
    raw = ""
    for _ in range(40):
        await page.sleep(2)
        raw = str(await page.evaluate("window.__mxResult") or "")
        if raw and raw != "None":
            break
    head, _, resp = raw.partition("###")
    if any(b in resp for b in BLOCK):
        log("  challenge on the search POST - letting the browser solve it", out)
        await page.sleep(15)
        await page.get(BASE + "/")
        await page.sleep(6)
        await page.evaluate(js)
        raw = ""
        for _ in range(30):
            await page.sleep(2)
            raw = str(await page.evaluate("window.__mxResult") or "")
            if raw and raw != "None":
                break
        head, _, resp = raw.partition("###")
    body_sent = str(await page.evaluate("window.__mxBody") or "")
    log(f"  search POST status {head.strip()[:40]} len={len(resp)}", out)
    if "Error Encountered" in resp:
        log("  server rejected the full form; body was: " + body_sent[:500], out)
    await page.sleep(2)
    return resp or await page.get_content()


GRID_CAP = 500   # the portal answers with at most this many rows per search
DOC_GAP = 0.35   # pause between documents: enough to not look like a flood
BURST = 40       # documents between the longer "behave" pauses
BURST_GAP = 3


def is_filed(status):
    """True for the grid's FILED status and any suffixed form of it.

    Kept deliberately generous on the word FILED ("Filed", "Filed (Non-SRS)")
    and strict about everything else, so no FILED case is ever missed.
    """
    return bool(re.match(r"^FILED\b", (status or "").strip().upper()))


def split_range(dfrom, dto):
    """(first day of the second half, last day of the first half)."""
    from datetime import datetime, timedelta
    a = datetime.strptime(dfrom, "%m/%d/%Y")
    b = datetime.strptime(dto, "%m/%d/%Y")
    mid = a + timedelta(days=(b - a).days // 2)
    return (mid + timedelta(days=1)).strftime("%m/%d/%Y"), mid.strftime("%m/%d/%Y")


def parse_cases(html):
    """The results grid, column-for-column.

    Columns (verified against the live page):
      0 Case Number  2 Description ('IN RE: The Estate of ...')  3 Type
      4 Status  7 Judge Name  8 File Date
    The case opens through the anchor's AlertName(<id>, 'cid') call.
    """
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html or "", flags=re.S | re.I):
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S | re.I)]
        if len(cells) < 5:
            continue
        cn = re.match(r"((?:19|20)?\d{2}-[A-Z]{2}-\d{4,7}(?:-[A-Z0-9]+)?)", cells[0], re.I)
        if not cn:
            continue
        idm = re.search(r"AlertName\((\d+)", tr)
        desc = cells[2]
        dec = re.search(r"(?i)estate\s+of\s+(.+)$", desc)
        rows.append({
            "case": cn.group(1).upper(),
            "desc": desc,
            "decedent": (dec.group(1).strip() if dec else desc),
            "type": cells[3],
            "status": cells[4],
            "judge": cells[7] if len(cells) > 7 else "",
            "filed": cells[8] if len(cells) > 8 else "",
            "cid": idm.group(1) if idm else "",
            "cells": cells,
        })
    return rows


# ----------------------------------------------------------------------- detail
DOC_JS = '''(() => {
  window.__mxDoc = '';
  fetch('/Case/DocViewer?pdfName=' + encodeURIComponent('%s'), {credentials: 'include'})
    .then(r => r.arrayBuffer().then(b => {
      const u = new Uint8Array(b);
      let s = '';
      for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
      window.__mxDoc = 'OK###' + r.status + '|' + (r.headers.get('content-type') || '') + '|' + u.length + '###' + btoa(s);
    })).catch(e => { window.__mxDoc = 'ERR###' + e; });
  return 'go';
})()'''


PRIME_JS = '''(() => {
  window.open = function () { return null; };
  pushDataAndShow('%s', 'D', %d);
  return 'ok';
})()'''


ALIVE_JS = "(() => (typeof pushDataAndShow === 'function') ? 'alive' : 'gone')()"


async def page_alive(page):
    """Still on the signed-in portal page (not on an Akamai page or an error page)."""
    try:
        return str(await page.evaluate(ALIVE_JS)) == "alive"
    except Exception:
        return False


async def recover_page(page, creds, out, tries=3):
    """Put the tab back on the signed-in search page after the pass drops it.

    Once the tab has landed on an Akamai block page or a network error page,
    every fetch from it fails for the rest of the run - that is what turned one
    dropped request into 90 dead cases. Navigation is the only way back.
    """
    for i in range(1, tries + 1):
        wait = 20 * i
        log(f"  page lost - reloading the portal ({i}/{tries}, cooling {wait}s)", out)
        await page.sleep(wait)
        try:
            await page.get(BASE + "/")
            await page.sleep(3)
            html = await page.get_content()
        except Exception as e:
            log(f"    reload error: {str(e)[:60]}", out)
            html = ""
        if html and not blocked(html) and await page_alive(page):
            if "Log off" not in html:
                log("  session dropped too - signing in again", out)
                if not await login(page, creds, out, manual=False):
                    continue
            log("  portal page is back", out)
            return True
    return False


class Session:
    """The live browser and tab, rebuilt from scratch when the portal cuts us off.

    The bot gate lets a session pull roughly 400-500 documents and then denies
    every request from that browser, including page loads, until it has been
    left alone for a while. Reloading the tab cannot clear that. What does work
    is a new browser process with the stale Akamai sensor cookies removed: the
    saved sign-in usually survives, so the rationed login POST is skipped.
    """

    def __init__(self, args, creds, profile, out):
        self.args, self.creds, self.profile, self.out = args, creds, profile, out
        self.browser = None
        self.page = None
        self.recycles = 0

    async def open(self):
        self.browser = await zd.start(headless=not self.args.show,
                                      user_data_dir=self.profile,
                                      browser_args=["--window-size=1366,900"])
        self.page = await self.browser.get(BASE + "/Account/Login")
        await self.page.sleep(4)
        return self.page

    async def close(self):
        b, self.browser, self.page = self.browser, None, None
        if b is not None:
            try:
                await b.stop()
            except Exception:
                pass
        # Let the profile's cookie database be released before it is opened.
        await asyncio.sleep(2)

    async def recycle(self, reason=""):
        """New browser, fresh sensor cookies, cooldown, signed in again."""
        self.recycles += 1
        log(f"  session cut ({reason or 'the portal stopped answering'}) - "
            f"recycling the session #{self.recycles}", self.out)
        await self.close()
        dropped = scrub_akamai(self.profile)
        log(f"    browser closed, {dropped} Akamai cookie(s) cleared from the profile",
            self.out)
        waits = (300, 600, 900, 1200)
        for i, wait in enumerate(waits * 5, 1):
            log(f"    cooling {wait}s, then attempt {i} to get back in", self.out)
            await asyncio.sleep(wait)
            try:
                page = await self.open()
            except Exception as e:
                log(f"    browser would not start: {str(e)[:60]}", self.out)
                continue
            html = ""
            try:
                html = await page.get_content()
            except Exception:
                pass
            if not html or blocked(html):
                log("    the portal is still refusing - clearing the cookies again", self.out)
                await self.close()
                scrub_akamai(self.profile)
                continue
            if "Log off" not in html:
                log("    signed out - signing in again", self.out)
                if not await login(page, self.creds, self.out, manual=self.args.show):
                    await self.close()
                    scrub_akamai(self.profile)
                    continue
            if await self._land_home():
                log("    back in - carrying on where it stopped", self.out)
                return True
            log("    signed in but the portal page will not load - clearing cookies again",
                self.out)
            await self.close()
            scrub_akamai(self.profile)
        log("    could not get the session back; the range will resume next run", self.out)
        return False

    async def _land_home(self):
        """Park the tab on the portal home page - the page pushDataAndShow lives on."""
        try:
            await self.page.get(BASE + "/")
            await self.page.sleep(3)
        except Exception:
            return False
        return await page_alive(self.page)


async def fetch_doc(page, tok, n, out, creds=None, sess=None):
    """The document as bytes, pulled through the signed-in page.

    The server streams nothing until the document has been opened the way the
    page opens it, so pushDataAndShow() runs first and the bytes follow.
    """
    for attempt in range(1, 4):
        blob, why = await _fetch_doc_once(page, tok, n, out)
        if blob:
            return blob
        if why in ("gone", "fetch-failed"):
            # The document did not fail - the tab did. A reload can fix a tab that
            # merely wandered off; a session cut needs a whole new browser.
            if creds is None:
                return None
            if await recover_page(page, creds, out, tries=2):
                continue
            if sess is not None and await sess.recycle("a document fetch lost the tab"):
                page = sess.page
                continue
            return None
        else:
            await page.sleep(min(2 * attempt, 8))
    return None


async def _fetch_doc_once(page, tok, n, out):
    """(bytes, reason). reason names why it failed so the caller can react."""
    safe_tok = tok.replace("\\", "\\\\").replace("'", "\\'")
    try:
        await page.evaluate(PRIME_JS % (safe_tok, n or 1))
        await page.sleep(0.3)
        await page.evaluate(DOC_JS % safe_tok)
    except Exception as e:
        log(f"    open failed: {str(e)[:60]}", out)
        return None, "gone"
    for _ in range(60):          # up to ~12s, checked every 200ms
        await page.sleep(0.2)
        try:
            raw = str(await page.evaluate("window.__mxDoc") or "")
        except Exception:
            return None, "gone"
        if not raw or raw == "None":
            continue
        head, _, rest = raw.partition("###")
        if head != "OK":
            if "Failed to fetch" in rest:
                return None, "fetch-failed"
            log(f"    doc error: {rest[:60]}", out)
            return None, "bad"
        meta, _, b64 = rest.partition("###")
        try:
            blob = base64.b64decode(b64)
        except Exception:
            return None, "bad"
        if blob[:4] == b"%PDF":
            return blob, "ok"
        log("    not a PDF [%s] starts %r" % (meta, blob[:12]), out)
        return None, "not-pdf"
    return None, "timeout"


def parse_documents(html):
    """Docket documents on a case page.

    Every filed document is a pushDataAndShow('<token>','D',n) link; the PDF
    itself comes from /Case/DocViewer?pdfName=<token>.
    """
    docs, seen = [], set()
    pat = r"<a[^>]*onclick=\"pushDataAndShow\('([^']+)'\s*,\s*'D'\s*,\s*(\d+)\)\"[^>]*>(.*?)</a>"
    for m in re.finditer(pat, html or "", flags=re.S | re.I):
        tok, n, inner = m.group(1), int(m.group(2)), m.group(3)
        if tok in seen:
            continue
        seen.add(tok)
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        if not label:
            keys = re.findall(r'sorttable_customkey="([^"]+)"', (html or "")[:m.start()])
            label = re.sub(r"\s+", " ", keys[-1]).strip() if keys else "document"
        docs.append({"tok": tok, "n": n, "label": label[:110]})
    return docs


def party_names(html):
    """Best guess at the decedent / party names shown on a case page."""
    names = []
    for m in re.finditer(r"(?is)<(?:h\d|div|span|td)[^>]*>\s*(?:Party|Defendant|Plaintiff|Decedent)[^<]*</[^>]+>\s*<[^>]+>([^<]{3,60})<", html or ""):
        names.append(m.group(1).strip())
    for m in re.finditer(r"(?is)Name[^<]{0,20}</t[dh]>\s*<t[dh][^>]*>([^<]{3,60})<", html or ""):
        names.append(m.group(1).strip())
    out = []
    for n in names:
        n = re.sub(r"\s+", " ", n).strip()
        if n and n.upper() not in [o.upper() for o in out] and not n.isdigit():
            out.append(n)
    return out


# ---------------------------------------------------------------------- downloads
async def save_url_as(page, url, path, out, tries=3):
    """Download through the browser's own session so Akamai sees its cookies."""
    for i in range(1, tries + 1):
        try:
            js = """(async () => {
              const r = await fetch(%s, {credentials:'include'});
              if (!r.ok) return 'ERR:' + r.status;
              const b = await r.arrayBuffer();
              let s = ''; const u = new Uint8Array(b);
              for (let i = 0; i < u.length; i++) s += String.fromCharCode(u[i]);
              return 'OK:' + btoa(s);
            })()""" % json.dumps(url)
            res = await page.evaluate(js)
            res = str(res)
            if res.startswith("OK:"):
                data = base64.b64decode(res[3:])
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if not data.startswith(b"%PDF"):
                    # A viewer page, not the file: keep it as .html so nothing is lost,
                    # and say so, rather than saving HTML under a .pdf name.
                    alt = re.sub(r"\.pdf$", ".html", path)
                    with open(alt, "wb") as f:
                        f.write(data)
                    return False, f"not a pdf ({len(data)}b -> {os.path.basename(alt)})"
                with open(path, "wb") as f:
                    f.write(data)
                return True, len(data)
            if res.startswith("ERR:403"):
                await page.sleep(30 * i)
                continue
            return False, res[:40]
        except Exception as e:
            await page.sleep(10 * i)
            err = str(e)[:60]
    return False, locals().get("err", "failed")


# --------------------------------------------------------------------------- main
async def search_window(page, dfrom, dto, out):
    """One search for a date window: every row the grid will give, pages followed."""
    html = await run_search(page, dfrom, dto, out)
    if not html or blocked(html):
        return None
    if "Error Encountered" in html:
        # The portal's own error page: the search was refused, not empty.
        log("  the search came back as 'Error Encountered' - refused, not an empty range", out)
        return None
    cases = parse_cases(html)
    if not cases:
        log("  no rows parsed; page text: " + plain(html)[:300], out)
    seen = {c["case"] for c in cases}
    for page_no in range(2, 41):
        moved = await page.evaluate("""(() => {
          const cands = [...document.querySelectorAll('a,button')].filter(e =>
            /^(next|next page|\u203a|\u00bb|>)$/i.test((e.innerText || e.value || '').trim()));
          const n = cands.find(e => !e.disabled && e.offsetParent !== null);
          if (!n) return 'no-next';
          n.click(); return 'clicked';
        })()""")
        if str(moved) != "clicked":
            break
        await page.sleep(5)
        nxt = await page.get_content()
        if blocked(nxt):
            log(f"    page {page_no} blocked; stopping pagination", out)
            break
        more = [c for c in parse_cases(nxt) if c["case"] not in seen]
        if not more:
            break
        log(f"    page {page_no}: +{len(more)} cases", out)
        seen.update(c["case"] for c in more)
        cases.extend(more)
    return cases


async def gather_cases(page, dfrom, dto, out, depth=0):
    """Every row in the range, splitting the range when the portal caps at 500.

    The search page states it returns at most the first 500 results, so a busy
    range would silently lose cases. Hitting the cap means the window is halved
    and each half searched, down to single days, until nothing is truncated.
    """
    rows = await search_window(page, dfrom, dto, out)
    if rows is None:
        return None
    log(f"  window {dfrom}..{dto}: {len(rows)} rows", out)
    if len(rows) >= GRID_CAP and dfrom != dto and depth < 8:
        second_from, first_to = split_range(dfrom, dto)
        log(f"  hit the {GRID_CAP}-row cap - splitting into {dfrom}..{first_to} "
            f"and {second_from}..{dto}", out)
        left = await gather_cases(page, dfrom, first_to, out, depth + 1)
        right = await gather_cases(page, second_from, dto, out, depth + 1)
        if left is None or right is None:
            return None
        return left + right
    return rows


def range_folder(dfrom, dto):
    """The per-run folder name: 2026-11-01_to_2026-11-30."""
    from datetime import datetime
    a = datetime.strptime(dfrom, "%m/%d/%Y").strftime("%Y-%m-%d")
    b = datetime.strptime(dto, "%m/%d/%Y").strftime("%Y-%m-%d")
    return f"{a}_to_{b}"


async def run(args):
    # Each date range gets its own folder under leads\: the case folders, the
    # resume state and the log all live inside it.
    root = os.path.abspath(args.out or DEFAULT_OUT)
    run_name = range_folder(args.date_from, args.date_to)
    out = os.path.join(root, "leads", run_name)
    os.makedirs(out, exist_ok=True)
    creds = json.load(open(CFG, encoding="utf-8"))
    state_path = os.path.join(out, "cases.json")
    state = json.load(open(state_path, encoding="utf-8")) if os.path.exists(state_path) else {"cases": {}}
    log(f"run folder: leads\\{run_name}\\  (this range only)", out)

    # A FRESH profile every run: a reused one carries the stale Akamai sensor
    # cookie (~-1) and the site then denies even the login page.
    # One profile for every run, so the sign-in survives between runs: the login
    # POST is the request the bot gate rations hardest.
    profile = args.profile or os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "LEE_PROBATE", "_profile")
    os.makedirs(profile, exist_ok=True)
    if getattr(args, "reset_session", False):
        dropped = scrub_akamai(profile)
        log(f"cleared {dropped} Akamai cookie(s) from the saved profile", out)
    sess = Session(args, creds, profile, out)
    page = await sess.open()
    try:
        # A saved profile usually still holds the auth cookie, and that skips the
        # one request Akamai blocks hardest: the login POST.
        ok = "Log off" in (await page.get_content())
        if ok:
            log("session already valid - no login needed", out)
        else:
            for wait in ((0,) if args.show else (0, 600, 900)):
                if wait:
                    log(f"waiting {wait}s for the Akamai cooldown", out)
                    await page.sleep(wait)
                ok = await login(page, creds, out, manual=args.show)
                if ok:
                    break
        if args.login_only:
            log("login-only run finished" + (" ok" if ok else " FAILED"), out)
            return 0 if ok else 2
        if not ok:
            # Do not give up on the first refusals: a fresh browser and a cooldown
            # is what gets past a block that no amount of retrying clears.
            log("could not sign in yet - recycling the session instead of giving up", out)
            if not await sess.recycle("sign-in was refused at the start"):
                log("could not log in - the site is still refusing; rerun later", out)
                return 2
            page = sess.page

        cases = await gather_cases(page, args.date_from, args.date_to, out)
        if cases is None and await sess.recycle("the search was refused"):
            page = sess.page
            cases = await gather_cases(page, args.date_from, args.date_to, out)
        if cases is None:
            log("search did not return a usable page", out)
            return 3
        if not cases:
            log("  no rows came back for this range", out)
        statuses = sorted({c.get("status", "") for c in cases if c.get("status")})
        log(f"search {args.date_from}..{args.date_to}: {len(cases)} rows over the whole range", out)
        log(f"  statuses seen: {statuses[:10]}", out)
        filed = [c for c in cases if is_filed(c.get("status", ""))]
        log(f"  kept status FILED: {len(filed)} of {len(cases)} rows"
            f" - nothing else is downloaded", out)
        seen_final, uniq = set(), []
        for c in filed:
            if c["case"] not in seen_final:
                seen_final.add(c["case"])
                uniq.append(c)
        cases = uniq
        if args.limit:
            cases = cases[:args.limit]

        failed_cases, failed_docs, streak = [], 0, 0
        wanted = len(cases)
        for idx, c in enumerate(cases, 1):
            cn = c["case"]
            if (state["cases"].get(cn) or {}).get("complete"):
                log(f"[{idx}/{len(cases)}] {cn} already pulled", out)
                continue
            if not c.get("cid"):
                log(f"[{idx}/{len(cases)}] {cn} no case id in the row", out)
                failed_cases.append(cn)
                continue
            # Cases open by fetch, so the tab stays on the portal home page: it
            # only needs reloading when it was actually lost.
            if not await page_alive(page):
                if not await recover_page(page, creds, out) \
                        and not await sess.recycle("the search page was lost"):
                    log("  cannot get the portal page back - stopping (re-run to finish)", out)
                    break
                page = sess.page
            detail = await open_case(page, c["cid"], out)
            for attempt in range(2):
                if cn.replace("-", "") in (detail or "").replace("-", ""):
                    break
                log(f"  case page came back without {cn}; recovering and retrying", out)
                if not await recover_page(page, creds, out):
                    if not await sess.recycle("a case page would not open"):
                        break
                    page = sess.page
                detail = await open_case(page, c["cid"], out)
            if blocked(detail):
                log(f"[{idx}/{len(cases)}] {cn} detail blocked", out)
                failed_cases.append(cn)
                streak += 1
                if streak >= 3:
                    if not await sess.recycle("three cases in a row were refused"):
                        log("  the site keeps refusing - stopping (re-run to finish)", out)
                        break
                    page = sess.page
                    streak = 0
                    continue
                continue
            if cn.replace("-", "") not in (detail or "").replace("-", ""):
                log(f"[{idx}/{len(cases)}] {cn} case page did not open - will retry next run", out)
                failed_cases.append(cn)
                streak += 1
                if streak >= 3:
                    if not await sess.recycle("three case pages in a row would not open"):
                        log("  three cases in a row would not open - stopping (re-run to finish)", out)
                        break
                    page = sess.page
                    streak = 0
                    continue
                continue
            streak = 0
            pages = os.path.join(out, "_pages")
            os.makedirs(pages, exist_ok=True)
            with open(os.path.join(pages, f"_detail_{safe(cn, 40)}.html"), "w", encoding="utf-8") as f:
                f.write(detail)
            names = party_names(detail)
            docs = parse_documents(detail)
            lead = safe(c.get("decedent") or (names[0] if names else cn))
            folder = os.path.join(out, lead)
            log(f"[{idx}/{len(cases)}] {cn} -> {lead} ({len(docs)} docs)", out)
            saved = []
            os.makedirs(folder, exist_ok=True)
            for di, d in enumerate(docs, 1):
                fname = f"{cn}__{di:02d}_{safe(d['label'], 45)}.pdf"
                path = os.path.join(folder, fname)
                if os.path.exists(path) and os.path.getsize(path) > 0:
                    # Already on disk from an earlier, interrupted run of this range.
                    saved.append({"name": fname, "bytes": os.path.getsize(path),
                                  "label": d["label"]})
                    continue
                blob = await fetch_doc(page, d["tok"], d["n"], out, creds, sess)
                page = sess.page
                if blob:
                    with open(path, "wb") as fh:
                        fh.write(blob)
                    saved.append({"name": fname, "bytes": len(blob), "label": d["label"]})
                else:
                    failed_docs += 1
                    log(f"    doc failed: {d['label'][:50]}", out)
                await page.sleep(DOC_GAP)
                if di % BURST == 0:
                    await page.sleep(BURST_GAP)
            state["cases"][cn] = {"case": cn, "names": names, "lead": lead,
                                  "cid": c["cid"], "status": c["status"],
                                  "decedent": c.get("decedent", ""), "docs": saved,
                                  "complete": len(saved) >= len(docs)}
            json.dump(state, open(state_path, "w", encoding="utf-8"), indent=1)
            if len(saved) < len(docs):
                failed_cases.append(cn)
            await page.sleep(1)
    finally:
        # Keep the session: it is what lets the next run skip the rationed login.
        if args.logoff:
            try:
                pg = locals().get("page")
                if pg is not None:
                    await pg.get(BASE + "/Account/LogOff")
                    await pg.sleep(2)
                    log("logged off - session released", out)
            except Exception:
                pass
        await sess.close()
    pdfs = 0
    for _, _, files in os.walk(out):
        pdfs += sum(1 for f in files if f.lower().endswith(".pdf"))
    got = sum(1 for c in cases if (state["cases"].get(c["case"]) or {}).get("complete"))
    missing = wanted - got
    incomplete = missing > 0 or failed_docs > 0
    log("summary: %d of %d FILED case(s) complete, %d PDF(s) in leads\\%s\\   "
        "(%d session recycle(s))"
        % (got, wanted, pdfs, run_name, sess.recycles), out)
    if incomplete:
        log("  INCOMPLETE: %d case(s) and %d document(s) still missing - "
            "run the same range again to finish (nothing is re-downloaded)"
            % (missing, failed_docs), out)
    record = {"from": args.date_from, "to": args.date_to, "filter": "FILED",
              "cases": got, "wanted": wanted, "missing": missing,
              "failed_docs": failed_docs, "complete": not incomplete,
              "pdfs": pdfs, "folder": out, "recycles": sess.recycles,
              "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    for path in (os.path.join(out, "_last_run.json"),
                 os.path.join(root, "_last_run.json")):
        try:
            json.dump(record, open(path, "w", encoding="utf-8"), indent=1)
        except Exception:
            pass
    log("done", out)
    return 0 if not incomplete else 4


def norm_date(s):
    """Accept 11/1/2026, 11-01-2026 or 2026-11-01 and return mm/dd/yyyy."""
    from datetime import datetime
    s = (s or "").strip()
    for fmt in ("%m/%d/%Y", "%m-%d-%Y", "%Y-%m-%d", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt).strftime("%m/%d/%Y")
        except ValueError:
            continue
    raise SystemExit(f"unreadable date: {s!r} (use mm/dd/yyyy)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="date_from", help="mm/dd/yyyy")
    ap.add_argument("--to", dest="date_to", help="mm/dd/yyyy")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--show", action="store_true", help="show the browser window")
    ap.add_argument("--login-only", action="store_true",
                    help="just sign in and keep the session in the saved profile")
    ap.add_argument("--profile", default=None, help="Chrome profile dir to keep the session in")
    ap.add_argument("--logoff", action="store_true", help="sign out when the run ends")
    ap.add_argument("--limit", type=int, default=0, help="stop after N cases (for testing)")
    ap.add_argument("--reset-session", action="store_true",
                    help="forget the saved Akamai cookies (use if every page is denied)")
    args = ap.parse_args()
    if args.login_only:
        args.date_from = args.date_from or "01/01/2000"
        args.date_to = args.date_to or "01/01/2000"
    if not args.date_from or not args.date_to:
        ap.error("--from and --to are required (mm/dd/yyyy)")
    args.date_from, args.date_to = norm_date(args.date_from), norm_date(args.date_to)
    from datetime import datetime
    if datetime.strptime(args.date_from, "%m/%d/%Y") > datetime.strptime(args.date_to, "%m/%d/%Y"):
        raise SystemExit("the from-date is after the to-date")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
