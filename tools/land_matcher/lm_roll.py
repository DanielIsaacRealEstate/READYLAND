"""State tax roll (Florida DOR NAL file) -> local SQLite index per county.

The DOR publishes every county's certified roll (owner, mailing address, site
address, DOR land-use code, just value, land sq ft) as a zip. The tool keeps the
zip in data\\, checks the DOR portal for a newer file every `roll_max_age_days`,
and rebuilds the index only when the file changed.
"""
import csv, datetime, io, json, os, re, sqlite3, sys, time, urllib.parse, zipfile
import lm_core as C

CO_NO = {"Lee": 46, "Lake": 45}
PORTAL = "https://floridarevenue.com/property/dataportal"
FOLDER = "/property/dataportal/Documents/PTO Data Portal/Tax Roll Data Files/NAL/%s"


def _fetcher(log):
    """Scrapling via the READYLAND core fetch layer (contract section 8)."""
    if C.ROOT not in sys.path:
        sys.path.insert(0, C.ROOT)
    try:
        from core.fetch import Fetch
        return Fetch(engine_id="land_matcher", log=lambda m: log(m, show=False), timeout=60, tries=3, min_gap=0.5)
    except Exception as e:
        log("  (core fetch layer not importable: %s - using Scrapling directly)" % type(e).__name__, show=False)
        return None


def _get_text(fx, url, headers):
    if fx is not None:
        p = fx.get(url, headers=headers, allow_escalate=False)
        body = (p.body or b"").decode("utf-8", "ignore") if isinstance(p.body, (bytes, bytearray)) else ""
        return body if '"Name"' in body or "<d:Name>" in body else (p.html or body)
    from scrapling.fetchers import Fetcher
    r = Fetcher.get(url, headers=headers, timeout=60)
    return r.body.decode("utf-8", "ignore") if isinstance(r.body, (bytes, bytearray)) else str(r.html_content)


def list_remote(county, log):
    """Newest DOR NAL file for the county: (name, url, modified) or None."""
    fx = _fetcher(log)
    yr = datetime.date.today().year
    try:
        for tag in ("%dF" % (yr + 1), "%dF" % yr, "%dF" % (yr - 1)):
            api = (PORTAL + "/_api/web/GetFolderByServerRelativeUrl('%s')/Files?$select=Name,Length,TimeLastModified"
                   % urllib.parse.quote(FOLDER % tag))
            try:
                txt = _get_text(fx, api, {"Accept": "application/json;odata=nometadata"})
            except Exception as e:
                log("  roll listing %s: %s" % (tag, str(e)[:80]), show=False)
                continue
            files = []
            try:
                files = json.loads(txt).get("value", [])
            except Exception:
                pass
            if not files:
                txt = txt.replace("&quot;", '"')
                for m in re.finditer(r'"Name"\s*:\s*"([^"]+)"', txt):
                    files.append({"Name": m.group(1), "TimeLastModified": ""})
            if not files:
                for m in re.finditer(r"<d:Name>([^<]+)</d:Name>.*?<d:TimeLastModified[^>]*>([^<]+)<", txt, re.S):
                    files.append({"Name": m.group(1), "TimeLastModified": m.group(2)})
            for f in files:
                n = f.get("Name", "")
                if re.match(r"^%s %d\b" % (county, CO_NO[county]), n) and n.lower().endswith(".zip"):
                    url = "https://floridarevenue.com" + urllib.parse.quote((FOLDER % tag) + "/" + n)
                    return n, url, f.get("TimeLastModified", "")
    finally:
        try:
            fx and fx.close()
        except Exception:
            pass
    return None


def _download(url, dest, log):
    tmp = dest + ".part"
    body = None
    try:
        from scrapling.fetchers import Fetcher
        r = Fetcher.get(url, timeout=900, retries=1)
        body = r.body if isinstance(r.body, (bytes, bytearray)) else None
    except Exception as e:
        log("  Scrapling download failed (%s) - trying plain download" % type(e).__name__, show=False)
    if body and body[:2] == b"PK":
        with open(tmp, "wb") as f:
            f.write(body)
    else:
        # resumable plain download (slow / flaky connections reset big transfers)
        import urllib.request
        for attempt in range(8):
            have = os.path.getsize(tmp) if os.path.exists(tmp) else 0
            hdr = {"User-Agent": "Mozilla/5.0"}
            if have:
                hdr["Range"] = "bytes=%d-" % have
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=120) as r:
                    mode = "ab" if have and r.status == 206 else "wb"
                    with open(tmp, mode) as f:
                        while True:
                            b = r.read(1 << 20)
                            if not b:
                                break
                            f.write(b)
                if zipfile.is_zipfile(tmp):
                    break
            except Exception as e:
                log("  download interrupted (%s) - resuming (%d/8)" % (type(e).__name__, attempt + 1))
                time.sleep(5 * (attempt + 1))
    if not zipfile.is_zipfile(tmp):
        os.remove(tmp)
        raise RuntimeError("downloaded roll is not a zip file")
    os.replace(tmp, dest)


def zip_path(county):
    return os.path.join(C.DATA, "NAL_%s.zip" % county)


def db_path(county):
    return os.path.join(C.DATA, "roll_%s.sqlite" % county)


def ensure(county, log, force=False):
    """Make sure the zip + index exist and are fresh enough. Never fatal if a copy exists."""
    meta_p = os.path.join(C.DATA, "roll_%s.json" % county)
    meta = C.load_json(meta_p, {})
    zp = zip_path(county)
    age_days = (time.time() - meta.get("checked", 0)) / 86400
    if force or not os.path.exists(zp) or age_days > C.cfg().get("roll_max_age_days", 45):
        log("Checking the Florida DOR portal for the newest %s tax roll..." % county)
        try:
            rem = list_remote(county, log)
            if rem:
                name, url, mod = rem
                if name != meta.get("name") or mod != meta.get("modified") or not os.path.exists(zp):
                    log("  downloading %s (one time, ~20-45 MB)..." % name)
                    _download(url, zp, log)
                    meta.update(name=name, modified=mod, url=url, built="")
                else:
                    log("  %s roll is current (%s)" % (county, name))
            else:
                log("  could not list the DOR portal - using the copy already here")
            meta["checked"] = time.time()
            C.atomic_json(meta_p, meta)
        except Exception as e:
            log("  roll refresh failed (%s: %s) - using the copy already here" % (type(e).__name__, str(e)[:80]))
    if not os.path.exists(zp):
        raise RuntimeError("no %s tax roll file yet and the DOR portal could not be reached" % county)
    st = os.path.getmtime(zp)
    if not os.path.exists(db_path(county)) or meta.get("built_from") != st:
        build(county, log)
        meta["built_from"] = st
        meta.setdefault("name", os.path.basename(zp))
        C.atomic_json(meta_p, meta)
    return meta


FIELDS = ["parcel", "owner", "mail1", "mail2", "mcity", "mstate", "mzip", "site", "scity", "szip", "uc", "jv", "lv",
          "sqft", "legal", "altkey", "sale_yr", "sale_prc", "yr"]


def build(county, log):
    log("Indexing the %s tax roll (first time after a new roll, about 1-2 minutes)..." % county)
    dp = db_path(county)
    tmp = dp + ".building"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    con.execute("CREATE TABLE p (pid INTEGER PRIMARY KEY, %s)" % ",".join(FIELDS))
    con.execute("CREATE TABLE t (tok TEXT, pid INTEGER)")
    zf = zipfile.ZipFile(zip_path(county))
    name = [n for n in zf.namelist() if n.lower().endswith(".csv")][0]
    rd = csv.DictReader(io.TextIOWrapper(zf.open(name), encoding="latin1", newline=""))
    rows, toks, n = [], [], 0
    for r in rd:
        n += 1
        try:
            own = (r.get("OWN_NAME") or "").strip()
            rows.append((n, r["PARCEL_ID"].strip(), own, r.get("OWN_ADDR1", "").strip(), r.get("OWN_ADDR2", "").strip(),
                         r.get("OWN_CITY", "").strip(), (r.get("OWN_STATE") or r.get("OWN_STATE_DOM") or "").strip(),
                         r.get("OWN_ZIPCD", "").strip(), r.get("PHY_ADDR1", "").strip(), r.get("PHY_CITY", "").strip(),
                         r.get("PHY_ZIPCD", "").strip(), C.dor3(r.get("DOR_UC")), C.money(r.get("JV")),
                         C.money(r.get("LND_VAL")), C.money(r.get("LND_SQFOOT")), (r.get("S_LEGAL") or "").strip(),
                         (r.get("ALT_KEY") or "").strip(), r.get("SALE_YR1", ""), r.get("SALE_PRC1", ""),
                         r.get("ASMNT_YR", "")))
            for tk in set(C.tokens(own)):
                if len(tk) >= 2 and tk.isalpha():
                    toks.append((tk, n))
        except Exception:
            continue
        if len(rows) >= 50000:
            con.executemany("INSERT INTO p VALUES (%s)" % ",".join("?" * (len(FIELDS) + 1)), rows)
            con.executemany("INSERT INTO t VALUES (?,?)", toks)
            rows, toks = [], []
            log("    %d parcels..." % n, show=False)
    if rows:
        con.executemany("INSERT INTO p VALUES (%s)" % ",".join("?" * (len(FIELDS) + 1)), rows)
        con.executemany("INSERT INTO t VALUES (?,?)", toks)
    con.execute("CREATE INDEX ti ON t(tok)")
    con.execute("CREATE INDEX pp ON p(parcel)")
    con.commit()
    con.close()
    os.replace(tmp, dp)
    log("  %s roll indexed: %d parcels" % (county, n))


class Roll:
    def __init__(self, county):
        self.county = county
        self.con = sqlite3.connect(db_path(county), check_same_thread=False)
        self.con.row_factory = sqlite3.Row

    def candidates(self, last_tok, first_toks):
        """Parcels whose owner name has the last-name token AND one of the first-name tokens."""
        q = ("SELECT p.* FROM p WHERE pid IN (SELECT pid FROM t WHERE tok=? INTERSECT "
             "SELECT pid FROM t WHERE tok IN (%s))" % ",".join("?" * len(first_toks)))
        return [dict(r) for r in self.con.execute(q, [last_tok] + list(first_toks))]

    def by_parcel(self, parcel):
        r = self.con.execute("SELECT * FROM p WHERE parcel=?", (parcel,)).fetchone()
        return dict(r) if r else None

    def by_owner_mail(self, owner, mail1):
        return [dict(r) for r in self.con.execute("SELECT * FROM p WHERE owner=? AND mail1=?", (owner, mail1))]
