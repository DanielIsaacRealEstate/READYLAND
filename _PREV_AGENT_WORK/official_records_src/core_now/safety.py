"""Never-break helpers: plain-English errors, retries, checkpoints, errors.csv, watchdog."""
import asyncio, csv, functools, json, os, random, threading, time, traceback


class EngineError(Exception):
    code = 1
    advice = "Read the log ([L] LOGS) and run it again."


class Blocked(EngineError):
    code = 2
    advice = "The county site is rate-limiting / showing a bot check. Wait 20-30 min, then RESUME."


class SearchFailed(EngineError):
    code = 3
    advice = "The results page did not load cleanly. RESUME in a few minutes."


class GeoBlocked(EngineError):
    code = 5
    advice = "The site refuses non-US connections. Put a US proxy in READYLAND\\config.json, then RESUME."


class CredsProblem(EngineError):
    code = 6
    advice = "Fill in the login file shown in SETUP / CHECK, then run again."


class SiteChanged(EngineError):
    code = 3
    advice = ("The county changed its web page layout, so the puller could not find '%s'. "
              "Saved what it had; tell Grok Bot 'site changed' with the log so the selector can be updated.")

    def __init__(self, what, url=""):
        super().__init__("site changed: could not find %s on %s" % (what, url or "the page"))
        self.what = what
        self.advice = self.advice % what


NET_ERRORS = (ConnectionError, TimeoutError, OSError)


def backoff(attempt, base=4.0, cap=180.0):
    return min(cap, base * (2 ** (attempt - 1))) * (0.75 + random.random() / 2)


def retry(tries=4, base=4.0, cap=120.0, on=(Exception,), log=None):
    """Decorator for sync or async callables: retry with exponential backoff + jitter."""
    def deco(fn):
        if asyncio.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def aw(*a, **k):
                for i in range(1, tries + 1):
                    try:
                        return await fn(*a, **k)
                    except on as e:
                        if i == tries or isinstance(e, (SiteChanged, CredsProblem)):
                            raise
                        w = backoff(i, base, cap)
                        if log:
                            log("  retry %d/%d in %ds after: %s" % (i, tries - 1, w, str(e)[:80]))
                        await asyncio.sleep(w)
            return aw

        @functools.wraps(fn)
        def w_(*a, **k):
            for i in range(1, tries + 1):
                try:
                    return fn(*a, **k)
                except on as e:
                    if i == tries or isinstance(e, (SiteChanged, CredsProblem)):
                        raise
                    w = backoff(i, base, cap)
                    if log:
                        log("  retry %d/%d in %ds after: %s" % (i, tries - 1, w, str(e)[:80]))
                    time.sleep(w)
        return w_
    return deco


async def watchdog(coro, seconds, what="page"):
    """await coro but give up after `seconds` (hung page) with a clear TimeoutError."""
    try:
        return await asyncio.wait_for(coro, timeout=seconds)
    except asyncio.TimeoutError:
        raise TimeoutError("%s hung for more than %ds" % (what, seconds))


def run_with_timeout(fn, seconds, *a, **k):
    """Sync watchdog: run fn in a thread, raise TimeoutError if it hangs."""
    box = {}

    def target():
        try:
            box["v"] = fn(*a, **k)
        except BaseException as e:  # noqa
            box["e"] = e
    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError("%s hung for more than %ds" % (getattr(fn, "__name__", "call"), seconds))
    if "e" in box:
        raise box["e"]
    return box.get("v")


def atomic_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


class Checkpoint:
    """Per-record progress saved after every record (atomic), so any stop resumes."""

    def __init__(self, run_dir, name="state.json"):
        self.path = os.path.join(run_dir, name)
        self.d = {"records": {}}
        if os.path.exists(self.path):
            try:
                self.d = json.load(open(self.path, encoding="utf-8"))
                self.d.setdefault("records", {})
            except Exception:
                os.replace(self.path, self.path + ".corrupt")

    def done(self, key):
        return bool((self.d["records"].get(key) or {}).get("complete"))

    def get(self, key):
        return self.d["records"].get(key) or {}

    def set(self, key, **v):
        cur = self.d["records"].get(key) or {}
        cur.update(v)
        cur["ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self.d["records"][key] = cur
        atomic_json(self.path, self.d)

    def meta(self, **v):
        self.d.setdefault("meta", {}).update(v)
        atomic_json(self.path, self.d)


class ErrorLog:
    """errors.csv in the run folder: one line per skipped record."""

    def __init__(self, run_dir):
        self.path = os.path.join(run_dir, "errors.csv")
        self.n = 0

    def add(self, record, stage, err):
        new = not os.path.exists(self.path)
        with open(self.path, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "record", "stage", "error", "detail"])
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), record, stage, type(err).__name__,
                        str(err)[:300].replace("\n", " ")])
        self.n += 1


def plain_reason(e):
    """One line a person can act on, from any exception."""
    if isinstance(e, EngineError):
        return str(e), e.advice, e.code
    s = str(e)
    name = type(e).__name__
    if "ConnectionClosed" in name or "WebSocket" in name:
        return ("the browser window was closed or crashed",
                "RESUME - finished records are kept.", 4)
    if isinstance(e, (TimeoutError, asyncio.TimeoutError)) or "timed out" in s.lower():
        return ("the site stopped answering (timeout)", "Check the internet, then RESUME.", 4)
    if isinstance(e, (ConnectionError, OSError)) and ("connect" in s.lower() or "network" in s.lower() or "resolve" in s.lower()):
        return ("the internet connection dropped", "Check the internet, then RESUME.", 4)
    if isinstance(e, PermissionError):
        return ("a file is open in another program (%s)" % s[:80], "Close it (Excel?) and RESUME.", 4)
    return ("unexpected error: %s: %s" % (name, s[:160]), "RESUME; if it repeats, send the log to Grok Bot.", 1)


def crash_report(run_dir, e):
    p = os.path.join(run_dir, "crash.txt")
    with open(p, "a", encoding="utf-8") as f:
        f.write("=== %s\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), traceback.format_exc()))
    return p
