"""Shared runner for every official_records_<county> engine.

    python engine.py --job <job.json>     (launcher)
    python engine.py --interactive        (standalone .bat: asks the questions itself)
"""
import asyncio, io, json, os, re, sys, time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))           # READYLAND
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from . import doctypes as DT  # noqa: E402

COUNTIES = os.path.join(HERE, "counties.json")


def county_cfg(cid):
    d = json.load(open(COUNTIES, encoding="utf-8-sig"))
    if cid not in d:
        raise SystemExit("county '%s' is not in %s" % (cid, COUNTIES))
    c = dict(d[cid]); c["id"] = cid
    return c


def adapter_for(cfg, t, log):
    p = cfg["platform"]
    if p == "acclaim":
        from .acclaim import Acclaim; return Acclaim(t, cfg, log)
    if p == "landmark":
        from .landmark import Landmark; return Landmark(t, cfg, log)
    if p == "publicsearch":
        from .publicsearch import PublicSearch; return PublicSearch(t, cfg, log)
    if p == "charlotte":
        from .charlotte import Charlotte; return Charlotte(t, cfg, log)
    raise SystemExit("unknown platform " + p)


# --------------------------------------------------------------------------- pdf
def to_pdf(pages):
    """pages: list of (bytes, kind) -> one PDF (bytes). Multi-page TIFFs are expanded."""
    from PIL import Image
    pdfs = [b for b, k in pages if k == "pdf"]
    imgs = []
    for b, k in pages:
        if k == "pdf":
            continue
        im = Image.open(io.BytesIO(b))
        n = getattr(im, "n_frames", 1)
        for f in range(n):
            im.seek(f)
            fr = im.convert("L") if im.mode in ("1", "L", "P", "LA") else im.convert("RGB")
            imgs.append(fr.copy())
    if imgs and not pdfs:
        out = io.BytesIO()
        imgs[0].save(out, "PDF", save_all=True, append_images=imgs[1:], resolution=200.0)
        return out.getvalue()
    from pypdf import PdfWriter, PdfReader
    w = PdfWriter()
    for b, k in pages:
        if k == "pdf":
            for pg in PdfReader(io.BytesIO(b)).pages:
                w.add_page(pg)
        else:
            w.append(PdfReader(io.BytesIO(to_pdf([(b, k)]))))
    out = io.BytesIO(); w.write(out)
    return out.getvalue()


def pdf_ok(path):
    try:
        from pypdf import PdfReader
        return len(PdfReader(path).pages) > 0
    except Exception:
        return False


def write_atomic(path, data):
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


# ------------------------------------------------------------------------- dates
def _d(s):
    return datetime.strptime(s, "%m/%d/%Y")


def chunks(df, dt, days):
    a, b = _d(df), _d(dt)
    out = []
    while a <= b:
        e = min(b, a + timedelta(days=days - 1))
        out.append((a.strftime("%m/%d/%Y"), e.strftime("%m/%d/%Y")))
        a = e + timedelta(days=1)
    return out


def split(df, dt):
    a, b = _d(df), _d(dt)
    if a >= b:
        return None
    mid = a + (b - a) / 2
    mid = datetime(mid.year, mid.month, mid.day)
    return [(df, mid.strftime("%m/%d/%Y")), ((mid + timedelta(days=1)).strftime("%m/%d/%Y"), dt)]


def norm_num(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


# ------------------------------------------------------------------------ runner
class Runner:
    def __init__(self, job, cfg):
        self.job, self.cfg = job, cfg
        self.log = job.log
        self.inputs = job.inputs
        self.mode = job.d.get("mode")
        self.cache = os.path.join(job.run_dir, "results.json")
        self.missing = 0
        self.pdfs = 0

    async def make_transport(self):
        from .transport import HttpT, BrowserT
        if self.cfg.get("transport") == "browser":
            show = bool(self.job.d.get("show_browser")) or bool(self.cfg.get("show_browser"))
            return BrowserT(self.job, self.log, show=show)
        return HttpT(self.job, self.log)

    # ---- search phase -------------------------------------------------------
    async def run_search(self, ad):
        mode, inp = self.mode, self.inputs
        labels = inp.get("types") or []
        if isinstance(labels, str):
            labels = [x.strip() for x in labels.split(",") if x.strip()]
        self.labels = labels or (DT.DEFAULT if mode == "range" else ["ALL document types"])
        all_types = await ad.doc_types()
        everything = "ALL document types" in self.labels
        type_ids = [] if everything else DT.match_types(all_types, self.labels)
        if mode == "range" and not type_ids and not everything:
            raise SystemExit("none of this county's document types match %s" % self.labels)
        if mode == "range" and everything:
            type_ids = [t[0] for t in all_types]
        if type_ids:
            self.log("document types searched: %d of %d portal types" % (len(type_ids), len(all_types)))
        recs = {}

        def add(rs, searched=None):
            for r in rs:
                k = r.get("doc_id") or norm_num(r.get("instrument"))
                if not k:
                    continue
                if k not in recs:
                    r["searched"] = searched or ""
                    recs[k] = r

        cap = getattr(ad, "cap", 2000)
        if mode == "range":
            df, dt = inp["date_from"], inp["date_to"]
            todo = chunks(df, dt, int(self.cfg.get("chunk_days", 31)))
            while todo:
                a, b = todo.pop(0)
                rs, total = await ad.search("types", {"type_ids": type_ids, "date_from": a, "date_to": b})
                if len(rs) >= cap or total > len(rs):
                    sp = split(a, b)
                    if sp:
                        self.log("  %s-%s hit the portal's %d-row cap - splitting the dates" % (a, b, cap))
                        todo = sp + todo
                        continue
                    self.log("  WARNING: %s alone has more than %d rows; the portal only shows the first %d" % (a, cap, cap))
                self.log("  %s to %s: %d documents" % (a, b, len(rs)))
                add(rs)
        elif mode in ("name", "party"):
            if mode == "name":
                vs = self.job.d.get("name_variants_struct") or []
                qs = []
                for v in vs:
                    q = (v["last"] + " " + (v.get("first") or "").replace("*", "") + (" " + v["middle"] if v.get("middle") else "")).strip()
                    if q and q not in qs:
                        qs.append(q)
                if not qs:
                    qs = [inp["name"].upper().replace(",", " ")]
            else:
                qs = [re.sub(r"\s+", " ", inp["party"].upper().replace(",", " ")).strip()]
            p = {"type_ids": type_ids, "date_from": inp.get("date_from") or "", "date_to": inp.get("date_to") or ""}
            for q in qs:
                q = re.sub(r"[^A-Z0-9 '&\-]", "", q.upper()).strip()
                if self.cfg["platform"] == "acclaim":
                    q = q.replace(" ", ",", 1) if mode == "name" else q
                rs, total = await ad.search("name", dict(p, name=q))
                self.log("  name '%s': %d documents" % (q, len(rs)))
                if len(rs) >= cap:
                    self.log("  WARNING: '%s' matched the portal cap of %d - add a date range to narrow it" % (q, cap))
                add(rs, q)
        elif mode in ("number", "case", "bookpage"):
            nums = inp.get("numbers") or []
            if isinstance(nums, str):
                nums = [x.strip() for x in re.split(r"[,;\n]+", nums) if x.strip()]
            for n in nums:
                try:
                    if mode == "case" or n.upper().startswith("CASE:"):
                        rs, _ = await ad.search("case", {"number": re.sub(r"(?i)^case:", "", n).strip()})
                    elif mode == "bookpage" or re.fullmatch(r"\s*\d+\s*[/\-]\s*\d+\s*", n):
                        bk, pg = re.split(r"\s*[/\-]\s*", n.strip())[:2]
                        rs, _ = await ad.search("bookpage", {"book": bk, "page": pg})
                    else:
                        rs, _ = await ad.search("instrument", {"number": n.strip()})
                except Exception as e:
                    self.job.record_error(n, "search", e)
                    continue
                self.log("  %s: %d documents" % (n, len(rs)))
                add(rs, n)
        elif mode == "legal":
            txt = inp.get("legal", "").strip()
            p = {"text": txt, "date_from": inp.get("date_from") or "", "date_to": inp.get("date_to") or ""}
            if self.cfg["platform"] == "acclaim":
                parts = [x.strip() for x in txt.split("|")]
                p.update(subdivision=parts[0], lot=parts[1] if len(parts) > 1 else "", block=parts[2] if len(parts) > 2 else "")
            kind = "parcel" if re.fullmatch(r"[0-9A-Z\-\.\s]{8,}", txt.upper()) and re.search(r"\d{5,}", txt) and self.cfg["platform"] == "landmark" else "legal"
            rs, _ = await ad.search(kind, p)
            self.log("  legal/parcel '%s': %d documents" % (txt, len(rs)))
            add(rs, None)
        else:
            raise SystemExit("unknown mode " + str(mode))

        out = []
        for r in recs.values():
            g = DT.row_group(r.get("doc_type"), r.get("direct", []) + r.get("reverse", []), self.labels)
            if g is None and not everything and mode in ("range", "name", "party") and type_ids:
                # The portal already filtered by type, so the row IS one of the chosen groups - but
                # only one group is safe to assume. With several chosen, mislabelling a deed as a
                # lis pendens would raise a false PRE_FORECLOSURE flag, so leave it unplaced.
                if DT.needs_party_filter(self.labels) or len(self.labels) > 1:
                    continue
                g = self.labels[0]
            r["group"] = g or ""
            out.append(r)
        return out

    # ---- per-record phase ---------------------------------------------------
    async def do_record(self, ad, r):
        job = self.job
        num = r.get("instrument") or ("%s-%s" % (r.get("book"), r.get("page")) if r.get("book") else r.get("doc_id"))
        searched = r.get("searched") if self.mode == "name" else None
        subject = DT.choose_subject(r.get("doc_type"), r.get("direct"), r.get("reverse"), searched)
        folder = job.lead_folder(subject, num)
        from .transport import DocNotReleased
        unreleased = False
        try:
            docs = await ad.documents(r)      # may raise -> caller logs + marks missing
        except DocNotReleased as e:
            # Permanent: the clerk has the image but has not released it. Flag it, do not retry.
            docs, unreleased = [], True
            self.log("  %s: image not released by the clerk - flagged, not retried" % (r.get("instrument") or num))
            self.unreleased = getattr(self, "unreleased", 0) + 1
        n = 0
        for label, payload, kind in docs:
            n += 1
            path = job.doc_path(folder, num, n, label or r.get("doc_type") or "DOCUMENT")
            if os.path.exists(path) and pdf_ok(path):
                continue
            data = payload if kind == "pdf" else to_pdf(payload)
            write_atomic(path, data)
            if not pdf_ok(path):
                os.remove(path)
                raise RuntimeError("saved document is not a readable PDF")
            self.pdfs += 1
        other = [x for x in (r.get("direct", []) + r.get("reverse", [])) if x != subject]
        parties = r.get("direct", []) + r.get("reverse", [])
        row = {
            "record_number": num, "record_type": r.get("doc_type", ""), "filed_date": r.get("record_date", ""),
            "subject_name": subject, "petitioner_name": "; ".join(other[:4]),
            "property": "; ".join(x for x in (r.get("parcel"), r.get("legal")) if x),
            "amount": r.get("consideration") if r.get("consideration") not in ("0", "0.0", "0.0000", "0.00") else "",
            "flags": "; ".join(DT.flags_for(r.get("doc_type"), parties)
                              + (["DOC_NOT_RELEASED"] if unreleased else [])),
            "status": "RECORDED", "folder_path": folder, "docs": str(n), "url": r.get("url", ""),
            "extra": json.dumps({"book": r.get("book"), "page": r.get("page"), "book_type": r.get("book_type"),
                                 "case_number": r.get("case"), "doc_id": r.get("doc_id"), "grantors": r.get("direct"),
                                 "grantees": r.get("reverse"), "group": r.get("group"), "pages": r.get("pages"),
                                 "comments": r.get("comments", "")}, ensure_ascii=False),
        }
        job.emit_lead(row, enrich=bool(self.cfg.get("enrich", True)))
        return folder, n

    async def sign_in(self, ad):
        """Use the user's portal login when READYLAND\\creds\\official_records_<county>.json exists.
        Values come only from job.creds() and are never printed or logged."""
        job = self.job
        if not job.d.get("creds_name"):
            from core import creds as C
            name = "official_records_" + self.cfg["id"]
            if not C.creds_file(name):
                self.log("no login file for this portal (public search, no sign-in needed)")
                return
            job.d["creds_name"] = name
        try:
            c = job.creds()
        except Exception as e:
            self.log("login file problem: %s - continuing as a public search" % e)
            return
        if not hasattr(ad, "login"):
            self.log("login file found; this portal searches publicly, so no sign-in step is needed")
            return
        ok = await ad.login(c)
        self.log("signed in to the portal: OK" if ok else "sign-in did not succeed - continuing as a public search")

    async def main(self):
        job = self.job
        from core.safety import Blocked
        t = await self.make_transport()
        ad = adapter_for(self.cfg, t, self.log)
        try:
            self.log("%s County official records (%s) - mode: %s" % (self.cfg["county"], self.cfg["platform"], self.mode))
            job.progress(0, 1, "opening the county site")
            await ad.open()
            await self.sign_in(ad)
            meta = job.checkpoint.d.get("meta", {})
            if meta.get("searched") and os.path.exists(self.cache):
                recs = json.load(open(self.cache, encoding="utf-8"))
                self.log("resume: %d documents from the earlier search" % len(recs))
            else:
                recs = await self.run_search(ad)
                with open(self.cache + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(recs, f)
                os.replace(self.cache + ".tmp", self.cache)
                job.checkpoint.meta(searched=True, found=len(recs))
            if not recs:
                self.log("0 matching documents for this search.")
                return job.finish(0, "0 matching documents", pdfs=0)
            limit = int(job.d.get("limit") or 0)
            if limit:
                recs = recs[:limit]
            total, done = len(recs), 0
            self.log("%d documents to pull (documents are downloaded for every one)" % total)
            for r in recs:
                key = r.get("doc_id") or norm_num(r.get("instrument"))
                if job.checkpoint.done(key):
                    done += 1
                    continue
                job.progress(done, total, "%s %s" % (r.get("doc_type", "")[:18], r.get("instrument", "")))
                try:
                    folder, n = await self.do_record(ad, r)
                    job.checkpoint.set(key, complete=True, folder=folder, docs=n)
                    self.log("  %s %s -> %d doc(s)" % (r.get("instrument") or key, r.get("doc_type", ""), n))
                except Blocked:
                    raise
                except (KeyboardInterrupt, asyncio.CancelledError):
                    raise
                except Exception as e:
                    self.missing += 1
                    job.checkpoint.set(key, complete=False, error=str(e)[:200])
                    job.record_error(r.get("instrument") or key, "documents", e)
                done += 1
                job.progress(done, total, "")
            msg = "%d documents, %d PDFs saved%s%s" % (total, self.pdfs,
                   (", %d could not be fetched - RESUME retries them" % self.missing) if self.missing else "",
                   (", %d flagged DOC_NOT_RELEASED (the clerk has not released them)" % self.unreleased)
                   if getattr(self, "unreleased", 0) else "")
            self.log(msg)
            return job.finish(4 if self.missing else 0, msg, pdfs=self.pdfs)
        finally:
            await ad_close(ad, t)


async def ad_close(ad, t):
    try:
        if hasattr(ad, "close"):
            await ad.close()
    except Exception:
        pass
    await t.close()


# ------------------------------------------------------------------ manifests
def modes():
    ch = DT.CHOICES
    return [
        {"id": "range", "label": "Document type + recorded date range (e.g. lis pendens last 7 days)",
         "inputs": [{"key": "types", "label": "Document types", "type": "multi", "choices": ch, "default": DT.DEFAULT},
                    {"key": "date_from", "label": "Recorded FROM (mm/dd/yyyy)", "type": "date"},
                    {"key": "date_to", "label": "Recorded TO (mm/dd/yyyy)", "type": "date"}]},
        {"id": "name", "label": "Person's name (+ automatic spelling variations)",
         "inputs": [{"key": "name", "label": "Name (LAST, FIRST MIDDLE)", "type": "name"},
                    {"key": "types", "label": "Only these document types", "type": "multi", "choices": ch, "default": ["ALL document types"]},
                    {"key": "date_from", "label": "Recorded FROM (blank = any)", "type": "date", "optional": True},
                    {"key": "date_to", "label": "Recorded TO (blank = any)", "type": "date", "optional": True}]},
        {"id": "party", "label": "Company / agency name (AHCA Medicaid, CITY OF..., a bank, an LLC)",
         "inputs": [{"key": "party", "label": "Party name as recorded (e.g. AGENCY FOR HEALTH CARE ADMIN)", "type": "text"},
                    {"key": "types", "label": "Only these document types", "type": "multi", "choices": ch, "default": ["ALL document types"]},
                    {"key": "date_from", "label": "Recorded FROM (mm/dd/yyyy)", "type": "date"},
                    {"key": "date_to", "label": "Recorded TO (mm/dd/yyyy)", "type": "date"}]},
        {"id": "number", "label": "Instrument / clerk file number(s)  (or BOOK/PAGE like 4790/882)",
         "inputs": [{"key": "numbers", "label": "Numbers, comma separated", "type": "list"}]},
        {"id": "case", "label": "Court case number(s) on recorded documents",
         "inputs": [{"key": "numbers", "label": "Case numbers, comma separated", "type": "list"}]},
        {"id": "legal", "label": "Legal description / parcel id",
         "inputs": [{"key": "legal", "label": "Subdivision words or parcel id (Acclaim: SUBDIVISION|LOT|BLOCK)", "type": "text"},
                    {"key": "date_from", "label": "Recorded FROM (blank = any)", "type": "date", "optional": True},
                    {"key": "date_to", "label": "Recorded TO (blank = any)", "type": "date", "optional": True}]},
    ]


# ---------------------------------------------------------------- entry points
def interactive(engine_dir):
    """Standalone .bat: ask the questions, build a job with core.launch, run it here."""
    from core import launch, registry
    eng = next((e for e in registry.load_all() if os.path.normcase(e.get("dir", "")) == os.path.normcase(engine_dir)), None)
    if not eng:
        print("engine not registered"); return 1
    print("\n  %s\n  %s\n" % (eng["name"], "=" * len(eng["name"])))
    ms = eng["modes"]
    for i, m in enumerate(ms, 1):
        print("   [%d] %s" % (i, m["label"]))
    last = os.path.join(eng["dir"], "_last_job.txt")
    if os.path.exists(last):
        print("   [R] RESUME the last search")
    while True:
        c = input("\n  Pick a search (number): ").strip().upper()
        if c == "R" and os.path.exists(last):
            jp = open(last, encoding="utf-8").read().strip()
            return launch.run_job(jp)
        if c.isdigit() and 1 <= int(c) <= len(ms):
            md = ms[int(c) - 1]; break
        print("  type a number from the list")
    while True:
        inputs = {}
        for inp in md["inputs"]:
            lab = inp.get("label") or inp["key"]
            if inp.get("type") == "multi":
                for j, ch in enumerate(inp["choices"], 1):
                    print("      %2d. %s" % (j, ch))
                dflt = ", ".join(inp.get("default") or [])
                v = input("    %s - numbers, comma separated [Enter = %s]: " % (lab, dflt)).strip()
                if v:
                    picks = []
                    for x in re.split(r"[,\s]+", v):
                        if x.isdigit() and 1 <= int(x) <= len(inp["choices"]):
                            picks.append(inp["choices"][int(x) - 1])
                    inputs[inp["key"]] = picks
                else:
                    inputs[inp["key"]] = inp.get("default") or []
            else:
                inputs[inp["key"]] = input("    %s: " % lab).strip()
        try:
            jp, job = launch.make_job(eng, md["id"], inputs)
            break
        except Exception as e:
            print("\n  That input is not usable: %s\n  Let's try again.\n" % e)
    if job.get("name_variants"):
        print("  name variations: " + " | ".join(job["name_variants"]))
    open(last, "w", encoding="utf-8").write(jp)
    return launch.run_job(jp)


def main(county_id, engine_dir):
    if "--help" in sys.argv:
        import scrapling, PIL, pypdf  # noqa: F401 (import check for the .bat preflight)
        print("official records engine for %s: python engine.py --job <job.json> | --interactive" % county_id)
        return 0
    if "--interactive" in sys.argv:
        try:
            return interactive(engine_dir)
        except KeyboardInterrupt:
            print("\n  stopped."); return 4
    from core.job import Job
    job = Job.from_argv()
    cfg = county_cfg(county_id)

    async def _m(j):
        return await Runner(j, cfg).main()
    return job.run(_m)
