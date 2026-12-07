"""Engine side of the contract: Job.from_argv() and helpers."""
import argparse, json, os, re, sys, time
from . import creds as _creds, master, summary
from .safety import Checkpoint, ErrorLog, plain_reason, crash_report, EngineError
from .profiles import profile_dir


def safe(name, n=80):
    s = re.sub(r"[^A-Za-z0-9]+", "_", (name or "").upper()).strip("_")
    return s[:n] or "UNKNOWN"


def safe_num(num):
    return re.sub(r"[^A-Za-z0-9\-]+", "_", (num or "").upper()).strip("_") or "NONUM"


class Job:
    def __init__(self, path):
        self.path = path
        with open(path, encoding="utf-8-sig") as f:
            self.d = json.load(f)
        self.run_dir = self.d["run_dir"]
        os.makedirs(self.run_dir, exist_ok=True)
        self.manifest = self.d.get("manifest") or {}
        self._leads = os.path.join(self.run_dir, "leads.jsonl")
        self._events = os.path.join(self.run_dir, "events.jsonl")
        self.emitted = 0
        self.checkpoint = Checkpoint(self.run_dir)
        from .seen import Seen
        self.seen = Seen(self.d.get("engine", "generic"))
        self.errors = ErrorLog(self.run_dir)

    # -- basic accessors
    def __getattr__(self, k):
        d = self.__dict__.get("d") or {}
        if k in d:
            return d[k]
        raise AttributeError(k)

    @property
    def inputs(self):
        return self.d.get("inputs") or {}

    @classmethod
    def from_argv(cls, argv=None):
        ap = argparse.ArgumentParser()
        ap.add_argument("--job", required=True)
        a, _ = ap.parse_known_args(argv)
        return cls(a.job)

    def creds(self):
        return _creds.load(self.d.get("creds_name"), self.manifest.get("creds_fields"))

    def profile(self):
        return self.d.get("profile_dir") or profile_dir(self.manifest.get("browser_profile"))

    # -- events
    def _event(self, ev):
        ev["ts"] = time.strftime("%H:%M:%S")
        with open(self._events, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")

    def log(self, msg):
        line = "%s %s" % (time.strftime("%H:%M:%S"), msg)
        print(line, flush=True)
        with open(os.path.join(self.run_dir, "run.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def progress(self, done, total, msg=""):
        self._event({"t": "progress", "done": done, "total": total, "msg": msg})
        print("@@PROGRESS %d/%d %s" % (done, total, msg), flush=True)

    # -- folders
    def lead_folder(self, subject, number):
        base = self.d["lead_base"]
        f = os.path.join(base, "%s__%s" % (safe(subject, 70), safe_num(number)))
        os.makedirs(f, exist_ok=True)
        return f

    @staticmethod
    def doc_path(folder, number, n, doctype, ext=".pdf"):
        return os.path.join(folder, "%s__%02d_%s%s" % (safe_num(number), n, safe(doctype, 50), ext))

    # -- leads
    def emit_lead(self, row, detail_html=None, enrich=True, write_master=True):
        row = dict(row)
        m = self.manifest
        for k, v in (("county", m.get("county")), ("state", m.get("state")),
                     ("source", m.get("source")), ("engine", self.d.get("engine"))):
            row.setdefault(k, v or "")
        folder = row.get("folder_path")
        if folder and enrich:
            try:
                row = summary.build(folder, row, detail_html)
            except Exception as e:
                self.log("  summary failed for %s: %s" % (row.get("record_number"), str(e)[:80]))
        with open(self._leads, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if write_master:
            try:
                a, u, q = master.upsert(row)
                if q:
                    self.log("  MASTER_LEADS.xlsx is open in Excel - row queued, saved next time")
            except Exception as e:
                self.log("  master write failed: %s" % str(e)[:100])
        self.emitted += 1
        self._event({"t": "lead", "record_number": row.get("record_number"),
                     "subject": row.get("subject_name"), "docs": row.get("docs", "")})
        return row

    def already_pulled(self, record):
        """Folder of an earlier complete pull of this record (any run), else None."""
        v = self.seen.get(self.manifest.get("county"), record)
        return v["folder"] if v else None

    def mark_pulled(self, record, folder, complete=True):
        self.seen.mark(self.manifest.get("county"), record, folder, complete)

    def record_error(self, record, stage, err):
        """Log one bad record to errors.csv and carry on (never fatal)."""
        self.errors.add(record, stage, err)
        self.log("  SKIPPED %s at %s: %s (logged to errors.csv; Resume retries it)"
                 % (record, stage, str(err)[:100]))

    def fetcher(self, **kw):
        from .fetch import Fetch
        return Fetch(self, **kw)

    def run(self, main_fn):
        """Run an engine's main (sync or async) so nothing ever ends in a raw traceback."""
        import asyncio
        try:
            rc = asyncio.run(main_fn(self)) if asyncio.iscoroutinefunction(main_fn) else main_fn(self)
            return rc if isinstance(rc, int) else 0
        except KeyboardInterrupt:
            return self.finish(4, "Stopped by you. Pick RESUME to continue where it stopped.")
        except BaseException as e:  # noqa
            reason, advice, code = plain_reason(e)
            p = crash_report(self.run_dir, e)
            self.log("STOPPED: " + reason)
            self.log("NEXT STEP: " + advice)
            self.log("(technical details saved to %s)" % p)
            return self.finish(code, reason + " - " + advice)

    def finish(self, code, summary_text="", **extra):
        res = {"code": code, "leads": self.emitted, "summary": summary_text, "errors": self.errors.n,
               "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
        res.update(extra)
        with open(os.path.join(self.run_dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
        self._event({"t": "done", "code": code, "summary": summary_text})
        return code
