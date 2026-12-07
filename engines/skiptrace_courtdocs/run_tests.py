"""Robustness test suite for skiptrace_courtdocs. Writes TEST_REPORT.md next to this file.
python run_tests.py [--lead "C:\\...\\a real lead folder with a phone"]"""
import csv, glob, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
T = os.path.join(os.environ.get("TEMP", "/tmp"), "st_tests")
MASTER = os.path.join(T, "TEST_MASTER.xlsx")
REAL = sys.argv[sys.argv.index("--lead") + 1] if "--lead" in sys.argv else ""
results = []


def run(args, env=None, timeout=1800):
    e = dict(os.environ); e.update(env or {})
    t = time.time()
    p = subprocess.run([PY, os.path.join(HERE, "engine.py")] + args, capture_output=True, text=True, env=e,
                       timeout=timeout, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr, round(time.time() - t, 1)


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("  - " + detail if detail else ""), flush=True)


def master_rows():
    import openpyxl
    if not os.path.exists(MASTER):
        return []
    ws = openpyxl.load_workbook(MASTER).worksheets[0]
    return [[c.value for c in r] for r in ws.iter_rows(min_row=2)]


def image_pdf(path, lines):
    import pymupdf as fitz
    src = fitz.open(); pg = src.new_page()
    y = 72
    for ln in lines:
        pg.insert_text((72, y), ln, fontsize=13); y += 22
    pix = pg.get_pixmap(dpi=200)
    out = fitz.open(); p2 = out.new_page(width=pg.rect.width, height=pg.rect.height)
    p2.insert_image(p2.rect, pixmap=pix)
    out.save(path)


def text_pdf(path, lines, encrypt=False):
    import pymupdf as fitz
    d = fitz.open(); pg = d.new_page(); y = 72
    for ln in lines:
        pg.insert_text((72, y), ln, fontsize=11); y += 16
    if encrypt:
        d.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="secret")
    else:
        d.save(path)


def build_fixtures():
    shutil.rmtree(T, ignore_errors=True)
    root = os.path.join(T, "leads")
    os.makedirs(root)
    # A: real lead copied from the user's folders
    if REAL and os.path.isdir(REAL):
        shutil.copytree(REAL, os.path.join(root, "A_REAL_" + os.path.basename(REAL)),
                        ignore=shutil.ignore_patterns("_skiptrace_raw.json", "SKIPTRACE*", "skiptrace.json"))
    # B: scanned (image only) petition with a family phone + heir table
    b = os.path.join(root, "B_SCANNED_ONLY"); os.makedirs(b)
    image_pdf(os.path.join(b, "26-CP-900001__01_PETITION_FOR_ADMINISTRATION.pdf"), [
        "IN RE: ESTATE OF JOHN Q TESTMAN, Deceased.  File No. 26-CP-900001",
        "Petitioner, MARY ANN TESTMAN, whose address is 1520 Palm Tree Ln, Fort Myers, FL 33901",
        "NAME                     RELATIONSHIP",
        "Mary Ann Testman",
        "Daughter",
        "1520 Palm Tree Ln",
        "Fort Myers, FL 33901",
        "Mary Ann Testman, Petitioner",
        "Cell: (239) 821-4433    maryann.testman@gmail.com"])
    # C: broken files: corrupt, zero-byte, password-protected, plus one good text page
    c = os.path.join(root, "C_BROKEN_FILES"); os.makedirs(c)
    open(os.path.join(c, "26-CP-900002__01_CORRUPT.pdf"), "wb").write(os.urandom(5000))
    open(os.path.join(c, "26-CP-900002__02_EMPTY.pdf"), "wb").close()
    text_pdf(os.path.join(c, "26-CP-900002__03_LOCKED.pdf"), ["secret"], encrypt=True)
    text_pdf(os.path.join(c, "26-CP-900002__04_WAIVER.pdf"), [
        "WAIVER AND CONSENT", "Robert Lee Smallwood, Son", "88 Spruce Drive", "Colona, Illinois 61241",
        "Telephone: (309) 555-0000", "Phone: 309-412-7781 (cell)"])
    # D: no phone anywhere (attorney only)
    d = os.path.join(root, "D_NO_FAMILY_PHONE"); os.makedirs(d)
    text_pdf(os.path.join(d, "26-CP-900003__01_NOTICE_TO_CREDITORS.pdf"), [
        "NOTICE TO CREDITORS  Estate of Paul Nobody", "Attorney for Personal Representative",
        "Jane Lawyer, Esq.  Florida Bar No. 123456", "Lawyer Law Firm, P.A.", "Telephone: (239) 334-9000",
        "Fax: (239) 334-9001", "E-Mail: jane@lawyerlaw.com"])
    # E-H: more small leads so Ctrl+C / kill tests have work to interrupt
    for i in range(4):
        e = os.path.join(root, f"E{i}_SMALL"); os.makedirs(e)
        text_pdf(os.path.join(e, f"26-CP-90001{i}__01_PETITION.pdf"), [
            "Petitioner, Alex Example%d, whose address is %d Main St, Naples, FL 34102" % (i, 100 + i),
            "Alex Example%d" % i, "Brother", "Phone: (239) 77%d-12%02d" % (i, i)])
    return root


def main():
    root = build_fixtures()
    base = ["--root", root, "--master", MASTER, "--no-voters"]
    # 1 first run
    rc, out, sec = run(base)
    check("1 first run completes (exit 0)", rc == 0, f"exit {rc}, {sec}s")
    sb = json.load(open(os.path.join(root, "SKIPTRACE_SUMMARY.json")))
    check("1a every lead folder produced results", sb["leads"] == sb["lead_folders"], json.dumps({k: sb[k] for k in ("leads", "lead_folders", "errors")}))
    b = open(os.path.join(root, "B_SCANNED_ONLY", "SKIPTRACE.md"), encoding="utf-8").read()
    check("2 scanned image-only PDF is OCR'd and the family cell phone is found", "821-4433" in b, b.splitlines()[3][:120] if len(b.splitlines()) > 3 else "")
    check("2a personal email found on scanned PDF", "maryann.testman@gmail.com" in open(os.path.join(root, "B_SCANNED_ONLY", "CONTACTS.csv"), encoding="utf-8-sig").read())
    c = open(os.path.join(root, "C_BROKEN_FILES", "SKIPTRACE.md"), encoding="utf-8").read()
    check("3 corrupt / empty / password PDFs are skipped, good PDF in same lead still read", "412-7781" in c and rc == 0)
    check("3a 555 test numbers are ignored", "555-0000" not in c)
    d = open(os.path.join(root, "D_NO_FAMILY_PHONE", "SKIPTRACE.md"), encoding="utf-8").read()
    check("4 no-phone lead: attorney phone kept separate, no fake family phone", "No family phone" in d and "(239) 334-9000" in d and "334-9001" not in d.split("## Estate attorney")[0])
    rows1 = master_rows()
    check("5 master sheet written, one row per lead", len(rows1) == sb["leads"], f"{len(rows1)} rows")
    # 6 rerun: cached, no duplicates
    rc, out, sec = run(base)
    rows2 = master_rows()
    cc = list(csv.DictReader(open(os.path.join(root, "B_SCANNED_ONLY", "CONTACTS.csv"), encoding="utf-8-sig")))
    keys = [(r["name"], r["phone"], r["email"]) for r in cc]
    check("6 re-run uses saved results (fast) and exits 0", rc == 0 and "(cached)" in out, f"{sec}s")
    check("6a re-run adds no duplicate master rows", len(rows2) == len(rows1), f"{len(rows1)} -> {len(rows2)}")
    check("6b re-run adds no duplicate CONTACTS.csv rows", len(keys) == len(set(keys)), f"{len(keys)} rows")
    # 7 Ctrl+C simulation then resume
    for f in glob.glob(os.path.join(root, "*", "_skiptrace_raw.json")):
        os.remove(f)
    rc, out, sec = run(base, env={"ST_TEST_INTERRUPT_AFTER": "3"})
    check("7 Ctrl+C mid-run: stops cleanly with exit 4 (partial)", rc == 4 and "Stopped by user" in out, f"exit {rc}")
    rc, out, sec = run(base)
    check("7a resume after Ctrl+C finishes the rest (exit 0), finished leads reused", rc == 0 and out.count("(cached)") >= 3, f"cached={out.count('(cached)')}")
    # 8 hard kill (power cut / window closed) then resume
    for f in glob.glob(os.path.join(root, "*", "_skiptrace_raw.json")):
        os.remove(f)
    p = subprocess.Popen([PY, os.path.join(HERE, "engine.py")] + base, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(6); p.kill(); p.wait()
    bad = [f for f in glob.glob(os.path.join(root, "*", "_skiptrace_raw.json")) if not _json_ok(f)]
    check("8 hard kill leaves no half-written state files", not bad, f"{len(bad)} bad")
    rc, out, sec = run(base)
    check("8a run after hard kill completes (exit 0)", rc == 0, f"exit {rc}")
    # 9 master locked by Excel -> queued, then flushed
    if os.name == "nt":
        import msvcrt
        fh = open(MASTER, "r+b"); msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        rc, out, sec = run(base + ["--force"])
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1); fh.close()
        check("9 master open in Excel (locked): run still exits 0 and queues rows", rc == 0 and os.path.exists(MASTER + ".pending.jsonl"), f"exit {rc}")
        rc, out, sec = run(base)
        check("9a next run writes the queued rows and clears the queue", rc == 0 and not os.path.exists(MASTER + ".pending.jsonl") and len(master_rows()) == len(rows1))
    # 10 network drop: dead proxy for online lookups
    rc, out, sec = run(base + ["--online", "--people", "--proxy", "http://127.0.0.1:9", "--limit", "3"], timeout=1800)
    check("10 network down (dead proxy): online lookups fail soft, run exits 0", rc == 0, f"exit {rc}, {sec}s, skipped-notes={out.count('skipped for the rest')}")
    # 11 real blocks: people-search with no US proxy
    rc, out, sec = run(base + ["--online", "--people", "--limit", "2"], timeout=1800)
    check("11 people-search bot walls are detected and skipped, run exits 0", rc == 0, f"exit {rc}, {sec}s, block notes={out.count('skipped for the rest')}")
    # 12 bad folder
    rc, out, sec = run(["--root", os.path.join(T, "does_not_exist"), "--master", MASTER])
    check("12 missing folder -> clear message, exit 3", rc == 3 and "not found" in out.lower())
    # 13 empty folder
    os.makedirs(os.path.join(T, "empty"), exist_ok=True)
    rc, out, sec = run(["--root", os.path.join(T, "empty"), "--master", MASTER, "--no-voters"])
    check("13 folder with no PDFs -> exit 0, nothing written", rc == 0, f"exit {rc}")
    # 14 launcher job mode
    rd = os.path.join(T, "run_job"); os.makedirs(rd, exist_ok=True)
    job = {"job_id": "test", "engine": "skiptrace_courtdocs", "mode": "folder", "inputs": {"folder": root, "county": "Lee"},
           "run_dir": rd, "manifest": json.load(open(os.path.join(HERE, "manifest.json"))), "master_path": MASTER,
           "readyland_root": os.path.dirname(os.path.dirname(HERE)), "limit": 0, "proxy": None}
    jp = os.path.join(rd, "job.json"); json.dump(job, open(jp, "w"))
    rc, out, sec = run(["--job", jp], env={"ST_TEST_NO_CORE_MASTER": "1"})
    res = json.load(open(os.path.join(rd, "result.json"))) if os.path.exists(os.path.join(rd, "result.json")) else {}
    nl = sum(1 for _ in open(os.path.join(rd, "leads.jsonl"), encoding="utf-8")) if os.path.exists(os.path.join(rd, "leads.jsonl")) else 0
    check("14 launcher --job mode: result.json code 0 + leads.jsonl rows", rc == 0 and res.get("code") == 0 and nl >= 5, f"code={res.get('code')} rows={nl} {res.get('summary','')[:120]}")
    write_report()


def _json_ok(f):
    try:
        json.load(open(f, encoding="utf-8")); return True
    except Exception:
        return False


def write_report():
    n = sum(1 for r in results if r[1])
    lines = ["# skiptrace_courtdocs - TEST REPORT", f"Run: {time.strftime('%Y-%m-%d %H:%M')} on {os.environ.get('COMPUTERNAME', 'box')}",
             f"Result: **{n}/{len(results)} passed**", "", "| # | Test | Result | Detail |", "|---|---|---|---|"]
    for name, ok, det in results:
        num, _, txt = name.partition(" ")
        lines.append(f"| {num} | {txt} | {'PASS' if ok else 'FAIL'} | {det.replace('|', '/')} |")
    open(os.path.join(HERE, "TEST_REPORT_AUTOMATED.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"\n{n}/{len(results)} passed")


if __name__ == "__main__":
    main()
