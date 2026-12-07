"""Build a slim phone/email index from the Florida voter extract.

Input : the Division of Elections monthly extract (Voter_Registration_YYYYMMDD.zip,
        or the folder of CNT_YYYYMMDD.txt files, or any single county .txt).
Output: fl_voters.sqlite with only voters that have a phone or an email.
Usage : python voter_index.py <zip|folder|txt> [out.sqlite] [--counties LEE,CHA,...]
"""
import io, os, re, sqlite3, sys, zipfile


def norm_addr(a):
    a = re.sub(r"[^A-Z0-9 ]", " ", (a or "").upper())
    a = re.sub(r"\b(STREET)\b", "ST", a); a = re.sub(r"\b(AVENUE)\b", "AVE", a)
    a = re.sub(r"\b(DRIVE)\b", "DR", a); a = re.sub(r"\b(ROAD)\b", "RD", a)
    a = re.sub(r"\b(BOULEVARD)\b", "BLVD", a); a = re.sub(r"\b(LANE)\b", "LN", a)
    a = re.sub(r"\b(COURT)\b", "CT", a); a = re.sub(r"\b(CIRCLE)\b", "CIR", a)
    a = re.sub(r"\b(PLACE)\b", "PL", a); a = re.sub(r"\b(TERRACE)\b", "TER", a)
    a = re.sub(r"\b(PARKWAY)\b", "PKWY", a); a = re.sub(r"\b(HIGHWAY)\b", "HWY", a)
    a = re.sub(r"\b(NORTH)\b", "N", a); a = re.sub(r"\b(SOUTH)\b", "S", a)
    a = re.sub(r"\b(EAST)\b", "E", a); a = re.sub(r"\b(WEST)\b", "W", a)
    a = re.sub(r"\b(APT|UNIT|STE|SUITE|NO)\b.*$", "", a)
    return re.sub(r"\s+", " ", a).strip()


def addr_key(a, z):
    """house number + first street word + zip5"""
    n = norm_addr(a).split()
    if not n or not n[0][0].isdigit():
        return ""
    w = next((t for t in n[1:] if t not in ("N", "S", "E", "W", "NE", "NW", "SE", "SW")), "")
    return f"{n[0]}|{w}|{(z or '')[:5]}"


def iter_files(src):
    if os.path.isdir(src):
        for f in sorted(os.listdir(src)):
            if f.lower().endswith(".txt") and "_H_" not in f.upper():
                yield f, open(os.path.join(src, f), "rb")
    elif src.lower().endswith(".zip"):
        z = zipfile.ZipFile(src)
        for n in z.namelist():
            if n.lower().endswith(".txt") and "_H_" not in n.upper():
                yield n, z.open(n)
    else:
        yield os.path.basename(src), open(src, "rb")


def build(src, out, counties=None):
    if os.path.exists(out):
        os.remove(out)
    db = sqlite3.connect(out)
    db.execute("""CREATE TABLE voters(county, voter_id, last, first, middle, suffix, res_addr, res_city,
                 res_zip, mail_addr, mail_city, mail_state, mail_zip, dob, phone, email, addr_key)""")
    db.execute("CREATE TABLE meta(k, v)")
    db.execute("INSERT INTO meta VALUES('source', ?)", (os.path.basename(src),))
    n_all = n_keep = 0
    if src.lower().endswith(".tsv.gz"):  # slim export made by this tool
        import gzip
        rows = []
        for line in gzip.open(src, "rt", encoding="utf-8"):
            if line.startswith("#"):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 15:
                continue
            if counties and f[0] not in counties:
                continue
            rows.append((f[0], "", *f[1:5], f[5], f[6], f[7], f[8], f[9], f[10], f[11], f[12], f[13], f[14], addr_key(f[5], f[7])))
            if len(rows) >= 200000:
                db.executemany("INSERT INTO voters VALUES(" + ",".join("?" * 17) + ")", rows); n_keep += len(rows); rows = []
                print(f"loaded {n_keep}", flush=True)
        db.executemany("INSERT INTO voters VALUES(" + ",".join("?" * 17) + ")", rows); n_keep += len(rows)
        n_all = n_keep
    for name, fh in ([] if src.lower().endswith(".tsv.gz") else iter_files(src)):
        cc = os.path.basename(name)[:3].upper()
        if counties and cc not in counties:
            continue
        rows = []
        for raw in io.TextIOWrapper(fh, encoding="latin-1", newline=""):
            f = raw.rstrip("\r\n").split("\t")
            if len(f) < 38:
                continue
            n_all += 1
            ph = re.sub(r"\D", "", (f[34] or "") + (f[35] or ""))
            em = (f[37] or "").strip().lower()
            if len(ph) != 10:
                ph = ""
            if not ph and "@" not in em:
                continue
            res = " ".join(x.strip() for x in (f[7], f[8]) if x.strip())
            res = re.sub(r"\s+", " ", res)
            mail = " ".join(x.strip() for x in (f[12], f[13], f[14]) if x.strip())
            rows.append((f[0], f[1], f[2].strip().upper(), f[4].strip().upper(), f[5].strip().upper(), f[3].strip().upper(),
                         res, f[9].strip().upper(), f[11].strip()[:5], mail, f[15].strip().upper(), f[16].strip().upper(),
                         f[17].strip()[:5], f[21].strip(), ph, em if "@" in em else "", addr_key(res, f[11])))
        db.executemany("INSERT INTO voters VALUES(" + ",".join("?" * 17) + ")", rows)
        n_keep += len(rows)
        print(f"{name}: kept {len(rows)}", flush=True)
    db.execute("CREATE INDEX ix_name ON voters(last, first)")
    db.execute("CREATE INDEX ix_addr ON voters(addr_key)")
    db.execute("INSERT INTO meta VALUES('rows_total', ?)", (n_all,))
    db.execute("INSERT INTO meta VALUES('rows_kept', ?)", (n_keep,))
    db.commit(); db.execute("VACUUM"); db.close()
    print(f"DONE voters={n_all} with_phone_or_email={n_keep} -> {out}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    cs = None
    if "--counties" in sys.argv:
        cs = set(sys.argv[sys.argv.index("--counties") + 1].upper().split(","))
        args = [a for a in args if a.upper() != ",".join(sorted(cs)) and a.upper().split(",")[0] not in cs]
    src = args[0]
    out = args[1] if len(args) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fl_voters.sqlite")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    build(src, out, cs)
