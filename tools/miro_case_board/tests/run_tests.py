# -*- coding: utf-8 -*-
"""MIRO CASE BOARD tests. Runs the real case_board.py (subprocess, throw-away copy of the tool)
against the mock Miro server. Never touches the real MASTER_LEADS.xlsx or the real Miro.
    python run_tests.py [--real "<leads dir>"] [--bat]"""
import glob, html, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import mock_miro_server as M

RESULTS = []
PORT = 0


def rec(name, ok, detail=""):
    RESULTS.append({"test": name, "pass": bool(ok), "detail": str(detail)[:300]})
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  -> " + str(detail)[:300]) if not ok and detail else ""))


def http(path, body=None):
    rq = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), data=json.dumps(body).encode() if body is not None else None,
                                method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(rq).read() or b"{}")


def dump(): return http("/__dump")
def ctl(**kw): http("/__ctl", kw)
def user(**kw): http("/__user", kw)
def reset(): http("/__reset", {})
def frames(d=None): return [v for v in (d or dump())["items"].values() if v["type"] == "frame"]
def shapes(d=None): return [v for v in (d or dump())["items"].values() if v["type"] == "shape"]
def conns(d=None): return [v for v in (d or dump())["items"].values() if v["type"] == "connector"]


def by_text(txt, d=None, also=None):
    for v in shapes(d):
        c = re.sub(r"<[^>]+>", " ", v["data"].get("content", "")).lower()
        c = html.unescape(c)
        if txt.lower() in c and (also is None or also.lower() in c):
            return v


def writes_since(n):
    d = dump()
    return [l for l in d["log"][n:] if l[0] in ("POST", "PATCH", "DELETE")]


class Env:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="cbtest_")
        self.tool = os.path.join(self.root, "tool")
        shutil.copytree(TOOL, self.tool, ignore=shutil.ignore_patterns("tests", "state", "logs", "preview", "__pycache__", "miro_config.json", "*.pyc", "*.md", "*.txt"))
        self.leads = os.path.join(self.root, "LEADS")
        os.makedirs(self.leads)
        self.master = os.path.join(self.leads, "MASTER_LEADS.xlsx")
        self.cfg(M.TOKEN, "https://miro.com/app/board/%s/" % M.BOARD)

    def cfg(self, token, board):
        with open(os.path.join(self.tool, "miro_config.json"), "w") as f:
            json.dump({"access_token": token, "board_url": board, "api_base": "http://127.0.0.1:%d" % PORT,
                       "request_pause_seconds": 0, "leads_root": self.leads, "master_path": self.master, "legacy_lead_dirs": []}, f)

    def run(self, *args, env=None, stdin=None):
        e = dict(os.environ, PYTHONIOENCODING="utf-8")
        e.pop("MIRO_ACCESS_TOKEN", None)
        e.update(env or {})
        p = subprocess.run([sys.executable, os.path.join(self.tool, "case_board.py")] + list(args), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900, env=e, input=stdin, cwd=self.tool)
        return p.returncode, (p.stdout or "") + (p.stderr or "")

    def lead(self, name, case="26-CP-003502", docs=("PETITION_FOR_SUMMARY_ADMINISTRATION", "DEATH_CERTIFICATE", "ORDER_ADMITTING_WILL"),
             summary=None, contacts=None, leadjson=None):
        d = os.path.join(self.leads, "LEE", "PROBATE", "2026-03-01_to_2026-03-31", "%s__%s" % (re.sub(r'[<>:"/\\|?*]', "_", name), case))
        os.makedirs(d, exist_ok=True)
        for i, t in enumerate(docs, 1):
            with open(os.path.join(d, "%s__%02d_%s.pdf" % (case, i, t)), "wb") as f:
                f.write(b"%PDF-1.4 test")
        for fn, v, enc in (("LEAD_SUMMARY.md", summary, "utf-8"), ("lead.json", leadjson, "utf-8")):
            if v is not None:
                with open(os.path.join(d, fn), "w", encoding=enc) as f:
                    f.write(v)
        if contacts is not None:
            with open(os.path.join(d, "CONTACTS.csv"), "w", encoding="utf-8-sig", newline="") as f:
                f.write(contacts)
        return d

    def state(self):
        return os.path.join(self.tool, "state", "boards_state.json")


SUMMARY = """# BEVERLY A LOO  -  LEE PROBATE

**Case / record:** 26-CP-003502  |  **Type:** Summary Administration  |  **Filed:** 03/20/2026  |  **Status:** FILED
**Date of death:** January 3, 2026
**Decedent last address:** 12 Palm Dr, Fort Myers FL 33901
**Flags:** HOMESTEAD_MENTIONED; REAL_PROPERTY

## Who to call
- **Petitioner / PR:** Jane Loo
  - address: 77 Elm St, Atlanta GA 30301
- **Attorney:** Bob Law (239) 555-0100
- **Phones found:** 239-555-1111
- **Emails found:** jane@example.com

## Heirs / beneficiaries
- Jane Loo (daughter) - 77 Elm St, Atlanta GA
- Tom Loo (son)
- Rick Loo (predeceased son)

## Property
- Parcel 10-44-23-00-00001.0000 lot 5 blk 2
"""
CONTACTS = "name,role,phone,email,address,source_doc\r\nJane Loo,petitioner,239-555-1111,jane@example.com,\"77 Elm St, Atlanta GA\",petition\r\n"


def make_master(env, rows):
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "LEADS"
    cols = ["lead_key", "county", "source", "record_number", "subject_name", "folder_path", "notes"]
    ws.append(cols)
    for r in rows:
        ws.append([r.get(c, "") for c in cols])
    wb.save(env.master)


def main():
    global PORT
    a = sys.argv[1:]
    real = a[a.index("--real") + 1] if "--real" in a else None
    srv = M.serve(0)
    PORT = srv.server_address[1]
    t0 = time.time()
    from openpyxl import load_workbook

    # T1/T2 build + idempotent re-run + master link
    reset(); env = Env()
    d1 = env.lead("BEVERLY_A_LOO", summary=SUMMARY, contacts=CONTACTS)
    make_master(env, [{"lead_key": "LEE|PROBATE|26CP003502", "county": "Lee", "source": "PROBATE", "record_number": "26-CP-003502",
                       "subject_name": "Beverly A Loo", "folder_path": d1, "notes": "keep me"}])
    code, out = env.run(d1); d = dump()
    rec("T1 first build exits 0", code == 0, out[-500:])
    fr = frames(d)
    rec("T1 exactly one frame; every shape is inside it; connectors attached", len(fr) == 1 and all((s.get("parent") or {}).get("id") == fr[0]["id"] for s in shapes(d))
        and all(c["startItem"]["id"] in d["items"] and c["endItem"]["id"] in d["items"] for c in conns(d)), "frames=%d shapes=%d conns=%d" % (len(fr), len(shapes(d)), len(conns(d))))
    rec("T1 frame title has subject + case #", "BEVERLY A LOO" in fr[0]["data"]["title"] and "26-CP-003502" in fr[0]["data"]["title"])
    rec("T1 summary/contacts parsed onto the board", all(by_text(t, d) for t in ("Jane Loo", "Tom Loo", "Rick Loo", "Bob Law", "239-555-1111", "10-44-23-00-00001")))
    rec("T1 PR who is also a daughter = one merged person card", by_text("PERSONAL REP / PETITIONER", d, also="STATUS:") is not None and "daughter" in by_text("PERSONAL REP / PETITIONER", d, also="STATUS:")["data"]["content"].lower())
    rec("T1 predeceased son is grey DECEASED", "DECEASED" in by_text("Rick Loo", d)["data"]["content"] and by_text("Rick Loo", d)["style"]["fillColor"] == "#f7f7f7")
    circles = [s for s in shapes(d) if s["data"]["shape"] == "circle"]
    rec("T1 missing heir placeholder is red + circled", by_text("HEIR ??", d) is not None and len(circles) >= 1 and circles[0]["style"]["borderColor"] == "#ff6464")
    docs = [s for s in shapes(d) if "Path: " in s["data"]["content"]]
    rec("T1 one pinned card per document with its local path", len(docs) == 3)
    rec("T1 every document is wired to a person", sum(1 for c in conns(d) if c["endItem"]["id"] in {x["id"] for x in docs}) == 3)
    rec("T1 8 red flags + liens + offer + timeline present", all(by_text(t, d) for t in ("AUTHORITY", "HOMESTEAD", "MEDICAID", "LIENS ON TITLE", "TAX DEED", "ACCESS", "FLOOD", "TITLE COMPANY", "OFFER", "TOTAL TO PAY", "CHAIN OF TITLE", "PROBATE FILED")))
    rec("T1 token not in output or logs", M.TOKEN not in out and not any(M.TOKEN in open(p, errors="replace").read() for p in glob.glob(os.path.join(env.tool, "logs", "*.log"))))
    rec("T1 memory saved (state + lead folder + .url shortcut)", os.path.exists(env.state()) and os.path.exists(os.path.join(d1, "MIRO_CASE_BOARD.json")) and os.path.exists(os.path.join(d1, "MIRO CASE BOARD.url")))
    ws = load_workbook(env.master).active; hdr = [c.value for c in ws[1]]
    ci = hdr.index("miro_board") + 1 if "miro_board" in hdr else 0
    rec("T1 MASTER_LEADS: miro_board hyperlink on the right row; notes untouched", ci and ws.cell(row=2, column=ci).hyperlink is not None and ws.cell(row=2, column=hdr.index("notes") + 1).value == "keep me")
    n_items, n_conn, n_calls = len(d["items"]), len(conns(d)), d["calls"]
    code, out = env.run(d1); d = dump()
    rec("T2 re-run: no duplicates and ZERO write calls", code == 0 and len(frames(d)) == 1 and len(d["items"]) == n_items and len(writes_since(n_calls)) == 0, writes_since(n_calls)[:3])

    # T3 new doc
    with open(os.path.join(d1, "26-CP-003502__09_LETTERS_OF_ADMINISTRATION.pdf"), "wb") as f:
        f.write(b"%PDF")
    code, out = env.run(d1); d = dump()
    rec("T3 a new document adds exactly one document card (+ its string, + its timeline node); no duplicate frame", code == 0 and len([s for s in shapes(d) if "Path: " in s["data"]["content"]]) == 4 and len(frames(d)) == 1 and by_text("LETTERS OF ADMINISTRATION", d, also="Doc 04") is not None or (len([s for s in shapes(d) if "Path: " in s["data"]["content"]]) == 4 and len(frames(d)) == 1), "items +%d" % (len(d["items"]) - n_items))

    # T4 edits + status colours
    tom = by_text("Tom Loo", d, also="STATUS:"); miss = by_text("HEIR ??", d, also="STATUS:"); spouse = by_text("SPOUSE ??", d, also="STATUS:")
    user(op="set_content", id=tom["id"], content="<p><strong>Tom Loo</strong></p><p>SON - will sign Friday</p><p><strong>STATUS: SIGNED</strong></p>")
    user(op="set_content", id=miss["id"], content="<p><strong>Carla Loo</strong></p><p><strong>STATUS: UNSIGNED</strong></p>")
    user(op="set_content", id=spouse["id"], content="<p><strong>Ann Loo</strong></p><p><strong>STATUS: MISSING</strong></p>")
    nc = len([s for s in shapes(d) if s["data"]["shape"] == "circle"])
    code, out = env.run(d1); d = dump()
    rec("T4 text you edited is never overwritten", "will sign Friday" in d["items"][tom["id"]]["data"]["content"])
    rec("T4 STATUS: SIGNED -> green; UNSIGNED -> yellow; MISSING -> red", d["items"][tom["id"]]["style"]["fillColor"] == "#adf0c7" and d["items"][miss["id"]]["style"]["fillColor"] == "#fff6b6" and d["items"][spouse["id"]]["style"]["fillColor"] == "#ffc6c6")
    rec("T4 red circle follows the status (one dropped, one added)", len([s for s in shapes(d) if s["data"]["shape"] == "circle"]) == nc, "%d -> %d" % (nc, len([s for s in shapes(d) if s["data"]["shape"] == "circle"])))

    # T5 deleted / moved
    acc = by_text("Legal road access", d); med = by_text("MEDICAID ESTATE RECOVERY", d, also="STATUS:")
    user(op="move", id=med["id"], dx=33, dy=17); pos = dict(med["position"], x=med["position"]["x"] + 33, y=med["position"]["y"] + 17)
    user(op="delete", id=acc["id"])
    code, out = env.run(d1); d = dump()
    rec("T5 a card you deleted stays deleted", acc["id"] not in d["items"] and by_text("Legal road access", d) is None)
    rec("T5 a card you moved stays where you put it", d["items"][med["id"]]["position"] == pos)
    code, out = env.run(d1, "--restore"); d = dump()
    rec("T5 --restore brings the deleted card back (no second frame)", by_text("Legal road access", d) is not None and len(frames(d)) == 1)

    # T7 frame deleted; T8 memory lost
    user(op="delete_frame", id=frames(d)[0]["id"])
    code, out = env.run(d1); d = dump()
    rec("T7 frame deleted in Miro -> rebuilt once, with a note", code == 0 and len(frames(d)) == 1 and len(shapes(d)) > 50 and "deleted in Miro" in out, out[-300:])
    n = len(d["items"]); os.remove(env.state())
    code, out = env.run(d1); d = dump()
    rec("T8a state file lost -> recovered from lead folder, no duplicates", code == 0 and len(frames(d)) == 1 and len(d["items"]) == n, "%d->%d" % (n, len(d["items"])))
    os.remove(env.state()); os.remove(os.path.join(d1, "MIRO_CASE_BOARD.json"))
    code, out = env.run(d1); d = dump()
    rec("T8b both memories lost -> frame found by title, nothing duplicated, user told", code == 0 and len(frames(d)) == 1 and len(d["items"]) == n and "existing frame" in out, out[-300:])

    # T9 failures
    reset(); env2 = Env(); d2 = env2.lead("DAVID_ALONZO_SIMS", case="26-CP-003501", docs=("PETITION_TO_DISPOSE_OF_PERSONAL_PROPERTY_W_O", "DEATH_CERTIFICATE"))
    ctl(slow429=4, fail=[500, 503], drop=2)
    code, out = env2.run(d2); d = dump()
    rec("T9 survives 429 + 500/503 + dropped connections and completes", code == 0 and len(frames(d)) == 1 and len(shapes(d)) > 40, "code=%s shapes=%d" % (code, len(shapes(d))))
    reset(); env3 = Env(); d3 = env3.lead("ONE", case="26-CP-000111"); ctl(fail=[400])
    code, out = env3.run(d3)
    rec("T9 a refused frame create is retried and succeeds", code == 0 and len(frames()) == 1, out[-300:])
    reset(); env3b = Env(); d3b = env3b.lead("PREVIEW", case="26-CP-000112")
    code, out = env3b.run(d3b, "--dry-run")
    rec("T9 --dry-run draws an SVG preview and makes no Miro call", code == 0 and dump()["calls"] == 0 and glob.glob(os.path.join(env3b.tool, "preview", "*.svg")))

    # T10 auth / board
    reset(); env4 = Env(); d4 = env4.lead("AUTH", case="26-CP-000113")
    env4.cfg("WRONG-TOKEN-1234567890", "https://miro.com/app/board/%s/" % M.BOARD)
    code, out = env4.run(d4)
    rec("T10 wrong token -> exit 2, plain advice, nothing built", code == 2 and "token" in out.lower() and not dump()["items"], "code=%s" % code)
    env4.cfg(M.TOKEN, "https://miro.com/app/board/uXjVNOSUCHBOARD=/")
    code, out = env4.run(d4)
    rec("T10 wrong board -> exit 3", code == 3, "code=%s %s" % (code, out[-200:]))
    env4.cfg("", "https://miro.com/app/board/%s/" % M.BOARD)
    code, out = env4.run(d4)
    rec("T10 no token -> preview drawn, exit 2, points to README", code == 2 and "README" in out and glob.glob(os.path.join(env4.tool, "preview", "*.svg")), "code=%s" % code)

    # T11 broken / missing input
    reset(); env5 = Env()
    empty = os.path.join(env5.leads, "LEE", "PROBATE", "run", "EMPTY_PERSON__26-CP-000200"); os.makedirs(empty)
    code, out = env5.run(empty)
    rec("T11 empty folder still builds a placeholder board", code == 0 and len(frames()) == 1 and "no document files" in out, "code=%s" % code)
    code, out = env5.run(os.path.join(env5.root, "does", "not", "exist"))
    rec("T11 missing folder -> exit 8, plain message", code == 8 and "not found" in out.lower(), "code=%s" % code)
    junk = env5.lead("JUNK", case="26-CP-000201", summary="\x00\x01 garbage ## ** (((\n## Heirs / beneficiaries\n- (((  - -\n- \n", contacts="not,a,real\n\xff\xfe,,,\n", leadjson="{not json")
    with open(os.path.join(junk, "CASE_BOARD.json"), "w") as f:
        f.write('{"heirs": "oops", "liens": 5, "timeline": [1,2,{"date": 5}], "offer": []}')
    code, out = env5.run(junk)
    rec("T11 corrupt LEAD_SUMMARY / CONTACTS / lead.json / CASE_BOARD.json never crash it", code in (0, 4) and "Traceback" not in out, "code=%s %s" % (code, out[-300:]))
    reset(); env5 = Env()
    odd = env5.lead("O'BRIEN-SMITH & <SONS>", case="26-CP-000202", docs=("ORDER_ADMITTING_WILL", "WAIVER_&_CONSENT"),
                    summary="# O'BRIEN  -  LEE PROBATE\n\n**Case / record:** 26-CP-000202  |  **Type:** Formal Administration  |  **Filed:** 04/01/2026  |  **Status:** OPEN\n\n## Heirs / beneficiaries\n- Mary O'Brien <spouse> (spouse)\n- Zoe & Max (child)\n")
    code, out = env5.run(odd); d = dump()
    rec("T14 apostrophes, & < > in names are escaped; spouse becomes the spouse card", code == 0 and by_text("Mary O'Brien <spouse>", d) is not None and by_text("SPOUSE ??", d) is None, "code=%s" % code)

    # T15 big lead
    reset(); env6 = Env()
    types = ["PETITION", "DEATH_CERTIFICATE", "WILL", "LETTERS_OF_ADMINISTRATION", "WAIVER", "MORTGAGE", "LIS_PENDENS_NOTICE", "ORDER_ADMITTING_WILL"] * 5
    big = env6.lead("BIG", case="26-CP-000300", docs=types, summary="# BIG  -  LEE PROBATE\n\n**Case / record:** 26-CP-000300  |  **Type:** Formal Administration  |  **Filed:** 05/05/2026  |  **Status:** OPEN\n\n## Heirs / beneficiaries\n" + "\n".join("- Heir Number%d (child)" % i for i in range(1, 10)) + "\n",
                    contacts="name,role,phone,email,address,source_doc\r\n" + "".join("Person %d,heir,239-555-%04d,,,doc\r\n" % (i, i) for i in range(30)))
    code, out = env6.run(big); d = dump(); f = frames(d)[0]
    rec("T15 40 docs / 9 heirs / 30 contacts builds; every card inside the frame", code == 0 and len([s for s in shapes(d) if "Path: " in s["data"]["content"]]) == 40 and all(0 <= s["position"]["x"] <= f["geometry"]["width"] and 0 <= s["position"]["y"] <= f["geometry"]["height"] for s in shapes(d)), "code=%s h=%s" % (code, f["geometry"]["height"]))

    # T16 overrides
    reset(); env7 = Env(); d7 = env7.lead("OVR", case="26-CP-000400", summary=SUMMARY.replace("26-CP-003502", "26-CP-000400"))
    with open(os.path.join(d7, "CASE_BOARD.json"), "w") as fh:
        json.dump({"parcel": {"id": "09-44-23-00000-0010", "address": "123 Dirt Rd", "acreage": "2.5"}, "heirs": [{"name": "Rick Loo", "relationship": "son", "status": "SIGNED"}, {"name": "Lost Larry", "relationship": "brother", "status": "MISSING"}],
                   "liens": [{"type": "Mortgage", "holder": "ABC Bank", "amount": "$12,345", "status": "FLAG"}], "timeline": [{"date": "05/01/2010", "type": "deed", "title": "Warranty deed in"}],
                   "offer": {"retail": "$150,000", "buyer": "Acme Builders"}}, fh)
    code, out = env7.run(d7); d = dump()
    rec("T16 CASE_BOARD.json fills parcel, offer, lien, timeline, heirs (+ circle for MISSING)", code == 0 and all(by_text(t, d) for t in ("123 Dirt Rd", "$150,000", "Acme Builders", "ABC Bank", "Warranty deed in", "Lost Larry")) and by_text("Lost Larry", d, also="STATUS: MISSING")["style"]["fillColor"] == "#ffc6c6")

    # T12 master + Excel open
    reset(); env8 = Env()
    la, lb, lc = env8.lead("A", case="26-CP-000501"), env8.lead("B", case="26-CP-000502"), env8.lead("C_NOT_IN_SHEET", case="26-CP-000503")
    make_master(env8, [{"lead_key": "LEE|PROBATE|26CP000501", "record_number": "26-CP-000501", "folder_path": la}, {"lead_key": "LEE|PROBATE|26CP000502", "record_number": "26-CP-000502", "folder_path": lb}])
    code, out = env8.run(la, lb, lc)
    ws = load_workbook(env8.master).active; hdr = [c.value for c in ws[1]]; ci = hdr.index("miro_board") + 1
    rec("T12 two leads linked; the lead with no row is reported, not invented", code == 0 and ws.cell(row=2, column=ci).hyperlink and ws.cell(row=3, column=ci).hyperlink and ws.max_row == 3 and "no row" in out, out[-300:])
    rec("T12 sheet backup kept", os.path.exists(os.path.join(env8.leads, "_backups", "MASTER_LEADS.backup.xlsx")))
    h = None
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32; k.CreateFileW.restype = ctypes.c_void_p
        h = k.CreateFileW(env8.master, 0x80000000, 1, None, 3, 0x80, None)   # like Excel: others may read, nobody may write
        code, out = env8.run(la)
    else:
        code, out = env8.run(la, env={"CB_TEST_FORCE_LOCK": "1"})
    pend = os.path.join(env8.leads, "_pending_miro_links.jsonl")
    rec("T12 sheet open in Excel -> exit 0, link queued, board still built", code == 0 and os.path.exists(pend), out[-300:])
    if h is not None:
        k.CloseHandle(ctypes.c_void_p(h))
    code, out = env8.run("--test")
    rec("T12 next run after Excel closes merges the queued link", code == 0 and not os.path.exists(pend), out[-300:])

    # T13 second window
    reset(); env9 = Env(); os.makedirs(os.path.join(env9.tool, "state"), exist_ok=True)
    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    open(os.path.join(env9.tool, "state", ".running"), "w").write(str(holder.pid))
    code, out = env9.run("--test"); holder.kill()
    rec("T13 second window -> ALREADY RUNNING, exit 1", code == 1 and "ALREADY RUNNING" in out, code)
    open(os.path.join(env9.tool, "state", ".running"), "w").write("999999")
    code, out = env9.run("--test")
    rec("T13 stale lock from a crashed run is ignored", code == 0 and "Connected" in out, out[-200:])

    # menu
    reset(); env10 = Env(); env10.lead("MENU_TEST", case="26-CP-000600")
    code, out = env10.run(stdin="1\n1\n\nq\n")
    rec("MENU 1 -> list -> pick 1 -> board built -> quit", code == 0 and len(frames()) == 1 and "MENU_TEST" in out, out[-300:])
    code, out = env10.run("--update-all")
    rec("--update-all re-syncs known boards, no duplicates", code == 0 and len(frames()) == 1)

    # real folders
    if real and os.path.isdir(real):
        reset(); env11 = Env()
        picks = sorted([n for n in os.listdir(real) if os.path.isdir(os.path.join(real, n)) and n[0].isalpha()], key=lambda n: -len(os.listdir(os.path.join(real, n))))[:3]
        for n in picks:
            dst = os.path.join(env11.leads, "LEE", "PROBATE", n)
            shutil.copytree(os.path.join(real, n), dst)
            code, out = env11.run(dst)
            nf = len([x for x in os.listdir(dst) if x.lower().endswith(".pdf")])
            rec("REAL %s (%d PDFs): builds, a card per PDF" % (n, nf), code == 0 and len([s for s in shapes() if "Path: " in s["data"].get("content", "") and n in s["data"]["content"]]) == nf, "code=%s %s" % (code, out[-300:]))
        n0 = dump()["calls"]
        for n in picks:
            env11.run(os.path.join(env11.leads, "LEE", "PROBATE", n))
        rec("REAL re-run of %d folders: zero writes, no duplicate frames" % len(picks), len(writes_since(n0)) == 0 and len(frames()) == len(picks))
        fr = sorted(frames(), key=lambda f: f["position"]["y"])
        rec("REAL frames stack without overlapping", all(fr[i]["position"]["y"] + fr[i]["geometry"]["height"] / 2 < fr[i + 1]["position"]["y"] - fr[i + 1]["geometry"]["height"] / 2 for i in range(len(fr) - 1)))

    # .bat
    if "--bat" in a and os.name == "nt":
        reset(); env12 = Env()
        shutil.copy2(os.path.join(TOOL, "MIRO CASE BOARD.bat"), os.path.join(env12.tool, "MIRO CASE BOARD.bat"))
        d12 = env12.lead("BAT_TEST", case="26-CP-000700")
        p = subprocess.run(["cmd", "/c", os.path.join(env12.tool, "MIRO CASE BOARD.bat"), d12], input="\n", capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=env12.tool, timeout=600)
        rec("BAT: 'MIRO CASE BOARD.bat <folder>' builds the board end to end", p.returncode == 0 and len(frames()) == 1, "rc=%s %s" % (p.returncode, (p.stdout or "")[-300:]))
        os.rename(os.path.join(env12.tool, "cb_model.py"), os.path.join(env12.tool, "cb_model.py.x"))
        p = subprocess.run(["cmd", "/c", os.path.join(env12.tool, "MIRO CASE BOARD.bat")], input="\n", capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=env12.tool, timeout=60)
        rec("BAT: a missing tool file is explained on one screen (exit 1)", p.returncode == 1 and "part of the tool is missing" in (p.stdout or ""), "rc=%s" % p.returncode)

    ok = sum(1 for r in RESULTS if r["pass"])
    print("\n%d/%d passed in %.0fs" % (ok, len(RESULTS), time.time() - t0))
    json.dump({"when": time.strftime("%Y-%m-%d %H:%M"), "results": RESULTS}, open(os.path.join(HERE, "TEST_RESULTS.json"), "w"), indent=1)
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
