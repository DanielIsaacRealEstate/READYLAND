# -*- coding: utf-8 -*-
"""MIRO CASE BOARD - build one deal's investigation-board frame on Miro.

Usage:
    python case_board.py                      interactive menu
    python case_board.py "<lead folder>" ...   build / update these leads (no menu)
    options: --dry-run   draw a preview SVG only, no Miro calls
             --restore   also re-create cards you deleted on the board
             --no-master don't touch MASTER_LEADS.xlsx
             --update-all  re-sync every board built before
             --test      only check the token + board
Exit codes: 0 ok, 1 crashed, 2 token missing/rejected, 3 board not reachable,
            4 finished with some errors, 8 bad input
"""
import atexit, ctypes, json, os, re, subprocess, sys, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cb_common as C
from cb_common import out, rule, box_top, box_end, box_row, GOLD, GREEN, GREY, RED, CYAN, WHT, YEL, DIM, R
import cb_model, cb_layout, cb_master, cb_miro

DOC_EXT = cb_model.DOC_EXT
LOCK_PATH = os.path.join(C.HERE, "state", ".running")


def _pid_alive(pid):
    try:
        if os.name == "nt":
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
            if not h:
                return False
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def take_lock():
    os.makedirs(os.path.dirname(LOCK_PATH), exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode()); os.close(fd)
            atexit.register(lambda: os.path.exists(LOCK_PATH) and os.remove(LOCK_PATH))
            return True
        except FileExistsError:
            try:
                pid = open(LOCK_PATH).read().strip()
            except Exception:
                pid = ""
            if pid.isdigit() and _pid_alive(pid) and int(pid) != os.getpid():
                return False
            try:
                os.remove(LOCK_PATH)
            except Exception:
                return False
    return False


def _is_lead_dir(path, names):
    if "LEAD_SUMMARY.md" in names or "lead.json" in names:
        return True
    return any(n.lower().endswith(DOC_EXT) for n in names)


def discover_leads(cfg, limit=5000):
    roots = []
    lr = C.leads_root(cfg)
    if lr and os.path.isdir(lr):
        roots.append((lr, 5))
    for d in C.legacy_dirs(cfg):
        if os.path.isdir(d):
            roots.append((d, 3))
    seen, found = set(), []
    for root, depth in roots:
        stack = [(root, 0)]
        while stack and len(found) < limit:
            p, d = stack.pop()
            try:
                names = os.listdir(p)
            except Exception:
                continue
            if d > 0 and not os.path.basename(p).startswith("_") and _is_lead_dir(p, names):
                key = os.path.normcase(os.path.abspath(p))
                if key not in seen:
                    seen.add(key)
                    nd = sum(1 for n in names if n.lower().endswith(DOC_EXT))
                    try:
                        mt = os.path.getmtime(p)
                    except Exception:
                        mt = 0
                    found.append({"folder": os.path.abspath(p), "name": os.path.basename(p), "docs": nd, "mtime": mt})
                continue
            if d < depth:
                for n in names:
                    q = os.path.join(p, n)
                    if os.path.isdir(q) and not n.startswith((".", "_")):
                        stack.append((q, d + 1))
    found.sort(key=lambda x: -x["mtime"])
    return found


class Ctx:
    def __init__(self, cfg, args):
        self.cfg, self.args = cfg, args
        self.token = cfg.get("access_token", "").strip()
        C.register_secret(self.token)
        self.board_id = C.board_id_from(cfg.get("board_url", ""))
        self.state = C.load_state()
        self.master = C.master_path(cfg)
        self.rows = None
        self.links = []

    def master_rows(self):
        if self.rows is None:
            self.rows = cb_master.read_rows(self.master) if not self.args.get("no_master") else []
        return self.rows

    def client(self):
        return cb_miro.Client(self.token, self.cfg.get("api_base") or "https://api.miro.com",
                              float(self.cfg.get("request_pause_seconds") or 0.12))

    def board_state(self):
        b = self.state.setdefault("boards", {}).setdefault(self.board_id or "_preview", {"leads": {}})
        b.setdefault("leads", {})
        return b


def write_lead_artifacts(folder, lead, res, board_id, entry):
    msgs = []
    try:
        with open(os.path.join(folder, "MIRO CASE BOARD.url"), "w", encoding="ascii", newline="\r\n") as f:
            f.write("[InternetShortcut]\r\nURL=%s\r\n" % res.url)
    except Exception as e:
        msgs.append("could not write the .url shortcut (%s)" % e)
    try:
        with open(os.path.join(folder, "MIRO_CASE_BOARD.json"), "w", encoding="utf-8") as f:
            json.dump({"board_id": board_id, "lead_key": lead.get("lead_key"), "url": res.url, "entry": entry,
                       "saved": time.strftime("%Y-%m-%d %H:%M:%S")}, f, indent=1)
    except Exception as e:
        msgs.append("could not save the board memory in the folder (%s)" % e)
    return msgs


def recover_entry(folder, board_id):
    try:
        with open(os.path.join(folder, "MIRO_CASE_BOARD.json"), encoding="utf-8") as f:
            j = json.load(f)
        if j.get("board_id") == board_id and isinstance(j.get("entry"), dict):
            return j["entry"]
    except Exception:
        pass
    return None


def build_one(ctx, folder, progress=None, dry=False):
    msgs = []
    folder = os.path.abspath(folder.strip().strip('"'))
    if not os.path.isdir(folder):
        return {"ok": False, "fatal": "Folder not found: %s" % folder, "code": 8}
    rows = ctx.master_rows()
    pre = cb_model.load_lead(folder)
    row = cb_master.find_row(rows, folder, pre.get("lead_key", "")) if rows else None
    lead = cb_model.load_lead(folder, master_row=row) if row else pre
    spec = cb_layout.build_spec(lead)
    out_d = {"ok": True, "lead": lead, "spec": spec, "messages": msgs}
    if dry or not ctx.token:
        os.makedirs(C.PREVIEW_DIR, exist_ok=True)
        base = re.sub(r"[^A-Za-z0-9_\-]+", "_", os.path.basename(folder))
        p = os.path.join(C.PREVIEW_DIR, base + ".svg")
        with open(p, "w", encoding="utf-8") as f:
            f.write(cb_layout.to_svg(spec, miro_dsl=False))
        with open(os.path.join(C.PREVIEW_DIR, base + ".json"), "w", encoding="utf-8") as f:
            json.dump({"title": spec.title, "w": spec.w, "h": spec.h, "items": spec.items, "conns": spec.conns}, f, indent=1)
        out_d["preview"] = p
        out_d["res"] = None
        return out_d
    bs = ctx.board_state()
    key = lead["lead_key"]
    entry = bs["leads"].get(key)
    if entry is None:
        entry = recover_entry(folder, ctx.board_id) or {}
        bs["leads"][key] = entry
    entry["folder"] = folder
    entry["subject"] = lead.get("subject", "")

    def save():
        C.save_state(ctx.state)

    b = cb_miro.Builder(ctx.client(), ctx.board_id, progress=progress, save=save, restore=bool(ctx.args.get("restore")))
    res = b.sync(spec, entry, ctx.cfg, bs)
    entry["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
    entry["url"] = res.url
    save()
    out_d["res"] = res
    if res.url:
        msgs += write_lead_artifacts(folder, lead, res, ctx.board_id, entry)
        ctx.links.append({"lead_key": lead.get("lead_key"), "folder": folder, "url": res.url})
    return out_d


def show_status(ctx):
    box_top()
    box_row("Board", ctx.board_id or "NOT SET  (menu 5)", GREEN if ctx.board_id else RED)
    box_row("Token", "saved (hidden)" if ctx.token else "NOT SET  (menu 5 / README.txt)", GREEN if ctx.token else RED)
    mp = ctx.master
    box_row("Pipeline", os.path.basename(mp) + ("" if mp and os.path.exists(mp) else "  (not found)"),
            WHT if mp and os.path.exists(mp) else YEL)
    n = len(ctx.board_state().get("leads", {})) if ctx.board_id else 0
    box_row("Boards built", "%d on this board" % n)
    box_end()
    print()


def verdict(ctx, r, name):
    print()
    if not r.get("ok"):
        out("FAILED: " + r.get("fatal", "unknown problem"), RED)
        return 8
    res, lead = r.get("res"), r["lead"]
    box_top()
    box_row("Lead", "%s  %s" % (lead.get("subject", "?"), lead.get("case_no", "")), WHT)
    box_row("Documents", "%d found in the folder" % len(lead.get("docs", [])))
    box_row("Read from", ", ".join(lead.get("sources", [])) or "folder name + filenames only", GREY)
    code = 0
    if res is None:
        box_row("Mode", "PREVIEW ONLY (no Miro call)", YEL)
        box_row("Preview", os.path.basename(r.get("preview", "")), GREEN)
        box_end()
        out("Open this file in your browser to see the layout:", GREY)
        out(r.get("preview", ""), CYAN)
    else:
        box_row("Board frame", "NEW" if res.new_frame else "UPDATED (same frame)", GREEN)
        box_row("Cards", "%d new, %d refreshed, %d unchanged, %d kept (you edited)" % (res.created, res.updated, res.unchanged, res.kept))
        box_row("Strings", "%d new connectors" % res.conns_created)
        if res.recolored or res.restored or res.skipped_deleted:
            box_row("Also", "%d recoloured, %d restored, %d left deleted" % (res.recolored, res.restored, res.skipped_deleted))
        if res.errors:
            box_row("Problems", "%d (see below)" % len(res.errors), RED)
            code = 4
        box_end()
        if res.url:
            out("Board link:", GREY)
            out(res.url, CYAN)
    for w in (res.warnings if res else []) + r.get("messages", []) + lead.get("warnings", []):
        out("note: " + w, YEL)
    if res:
        for e in res.errors[:8]:
            out("problem: " + e, RED)
        if len(res.errors) > 8:
            out("... and %d more (see logs\\)" % (len(res.errors) - 8), RED)
    return code


def finish_master(ctx):
    if ctx.args.get("no_master") or not ctx.links:
        return
    rows = ctx.master_rows() or []
    links = []
    for l in ctx.links:
        row = cb_master.find_row(rows, l["folder"], l["lead_key"]) if rows else None
        if row and row.get("lead_key"):
            l = dict(l, lead_key=str(row["lead_key"]))
        links.append(l)
    w, qd, msg = cb_master.write_links(ctx.master, links)
    if w:
        out("Spreadsheet: wrote %d Miro link(s) into %s (column miro_board)." % (w, os.path.basename(ctx.master)), GREEN)
    if qd or not w:
        out("Spreadsheet: %s" % msg, YEL)
    elif msg not in ("ok", ""):
        out("Spreadsheet: " + msg, YEL)


def flush_pending(ctx):
    if ctx.args.get("no_master") or not ctx.master or not os.path.exists(cb_master.pending_path(ctx.master)):
        return
    w, qd, msg = cb_master.write_links(ctx.master, [])
    if w:
        out("Spreadsheet: merged %d queued Miro link(s)." % w, GREEN)
    elif qd:
        out("Spreadsheet: still locked - %d link(s) stay queued." % qd, YEL)


def progress_cb(done, total, what):
    if not sys.stdout.isatty():
        if done >= total:
            print("  built %d items/connectors" % total)
        return
    w = 30
    fill = int(w * done / max(1, total))
    sys.stdout.write("\r  %s[%s%s] %3d/%d%s " % (GREEN, "#" * fill, "-" * (w - fill), done, total, R))
    sys.stdout.flush()
    if done >= total:
        sys.stdout.write("\n")


def run_builds(ctx, folders, dry=False):
    worst = 0
    for i, f in enumerate(folders, 1):
        out("[%d/%d]  %s" % (i, len(folders), os.path.basename(f.rstrip("\\/"))), GOLD)
        try:
            r = build_one(ctx, f, progress=progress_cb, dry=dry)
        except cb_miro.AuthError as e:
            print()
            out("Miro said no: %s" % e, RED)
            out("Fix the token (menu 5 or README.txt), then run again.", GREY)
            return 2
        except cb_miro.MiroError as e:
            print()
            C.log("MiroError: %s" % e)
            out("Miro problem: %s" % e, RED)
            worst = max(worst, 3 if e.kind in ("notfound", "forbidden") else 4)
            continue
        except Exception as e:
            print()
            C.log_exc("build_one")
            out("Unexpected problem on this lead (skipped): %s" % e, RED)
            out("Details are in logs\\ - the other leads are not affected.", GREY)
            worst = max(worst, 4)
            continue
        worst = max(worst, verdict(ctx, r, f))
        print()
    if not dry and ctx.token:
        finish_master(ctx)
    return worst


def pick_leads(ctx, leads):
    flt = ""
    while True:
        view = [l for l in leads if flt.lower() in l["name"].lower()] if flt else leads
        print()
        out("LEAD FOLDERS%s   (%d found)" % ("  matching '%s'" % flt if flt else "", len(view)), GOLD)
        rule()
        built = ctx.board_state().get("leads", {}) if ctx.board_id else {}
        folders_built = {os.path.normcase(v.get("folder", "")) for v in built.values()}
        for i, l in enumerate(view[:25], 1):
            mark = "[board]" if os.path.normcase(l["folder"]) in folders_built else "       "
            out("%3d  %s %-38s %3d docs   %s" % (i, mark, l["name"][:38], l["docs"], time.strftime("%Y-%m-%d", time.localtime(l["mtime"]))), WHT)
        if len(view) > 25:
            out("... %d more - type part of a name to filter" % (len(view) - 25), GREY)
        rule()
        out("Type number(s) like 1 or 2,5   |  text = filter by name  |  P = paste a folder path", GREY)
        out("B = browse for a folder        |  Enter = back", GREY)
        try:
            a = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            return []
        if not a:
            return []
        if a.lower() == "p":
            p = input("  folder path: ").strip().strip('"')
            return [p] if p else []
        if a.lower() == "b":
            p = browse_folder()
            return [p] if p else []
        if re.match(r"^[\d,\s]+$", a):
            picks = []
            for n in re.findall(r"\d+", a):
                k = int(n)
                if 1 <= k <= min(25, len(view)):
                    picks.append(view[k - 1]["folder"])
            if picks:
                return picks
            out("No such number.", RED)
        else:
            flt = a


def browse_folder():
    ps = ("Add-Type -AssemblyName System.Windows.Forms; $d=New-Object System.Windows.Forms.FolderBrowserDialog; "
          "$d.Description='Pick a lead folder (the one holding the PDFs)'; if($d.ShowDialog() -eq 'OK'){Write-Output $d.SelectedPath}")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True, timeout=300)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def test_connection(ctx):
    if not ctx.token:
        out("No token yet. Open README.txt and follow steps 1-6, then use menu 5.", RED)
        return 2
    if not ctx.board_id:
        out("No board set. Menu 5 -> paste your Miro board URL.", RED)
        return 3
    try:
        info = cb_miro.Builder(ctx.client(), ctx.board_id).check_board()
        out("Connected.  Board: %s" % (info.get("name") or "(unnamed)"), GREEN)
        return 0
    except cb_miro.AuthError as e:
        out("Token rejected: %s" % e, RED)
        return 2
    except cb_miro.MiroError as e:
        out("Could not open the board: %s" % e, RED)
        return 3


def settings(ctx):
    import getpass
    while True:
        print()
        out("SETTINGS", GOLD)
        out("1  Miro board URL    (now: %s)" % (ctx.board_id or "not set"), WHT)
        out("2  Miro access token (now: %s)" % ("saved" if ctx.token else "not set"), WHT)
        out("Enter = back", GREY)
        a = input("  > ").strip()
        if a == "1":
            u = input("  paste the board URL: ").strip()
            bid = C.board_id_from(u)
            if not bid:
                out("That does not look like a Miro board link (https://miro.com/app/board/....).", RED)
                continue
            ctx.cfg["board_url"] = u
            C.save_config(ctx.cfg)
            ctx.board_id = bid
            out("Saved.", GREEN)
        elif a == "2":
            t = getpass.getpass("  paste the token (hidden, nothing shows as you paste): ").strip()
            if len(t) < 10:
                out("That is too short to be a token.", RED)
                continue
            ctx.cfg["access_token"] = t
            C.save_config(ctx.cfg)
            ctx.token = t
            C.register_secret(t)
            out("Saved in miro_config.json on this PC only.", GREEN)
        else:
            return


def menu(ctx):
    while True:
        print()
        show_status(ctx)
        out("1  Build / update a deal board   (pick from the list)", WHT)
        out("2  Build from a folder path      (paste or browse)", WHT)
        out("3  Update ALL boards built before (picks up new documents)", WHT)
        out("4  Test the Miro connection", WHT)
        out("5  Settings: board URL, access token", WHT)
        out("6  Preview only (draw an SVG, no Miro, no token needed)", WHT)
        out("R  Restore cards I deleted on the board (next build)", WHT)
        out("Q  Quit", WHT)
        rule()
        try:
            a = input("  > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 0
        if a in ("q", "x", "quit", "exit"):
            return 0
        if a == "r":
            ctx.args["restore"] = not ctx.args.get("restore")
            out("Restore deleted cards: %s" % ("ON for the next build" if ctx.args["restore"] else "off"), YEL)
        elif a in ("1", "6"):
            dry = a == "6"
            if not dry and not (ctx.token and ctx.board_id):
                out("Set the board URL and token first (menu 5, README.txt) - or use 6 for a preview.", RED)
                continue
            print()
            out("Scanning for lead folders ...", GREY)
            leads = discover_leads(ctx.cfg)
            if not leads:
                out("No lead folders found. Use 2 and paste a folder path.", YEL)
                continue
            f = pick_leads(ctx, leads)
            if f:
                run_builds(ctx, f, dry=dry)
        elif a == "2":
            p = input("  folder path (or B to browse): ").strip().strip('"')
            if p.lower() == "b":
                p = browse_folder()
            if p:
                if not (ctx.token and ctx.board_id):
                    out("No token/board yet - drawing a preview instead.", YEL)
                run_builds(ctx, [p], dry=not (ctx.token and ctx.board_id))
        elif a == "3":
            if not (ctx.token and ctx.board_id):
                out("Set the board URL and token first.", RED)
                continue
            fs = [v["folder"] for v in ctx.board_state().get("leads", {}).values() if v.get("folder") and os.path.isdir(v["folder"])]
            if not fs:
                out("Nothing built on this board yet.", YEL)
                continue
            out("Updating %d board(s) ..." % len(fs), GOLD)
            run_builds(ctx, fs)
        elif a == "4":
            test_connection(ctx)
        elif a == "5":
            settings(ctx)
        else:
            out("Pick 1-6, R or Q.", GREY)
        try:
            input("\n  Press Enter to continue ...")
        except (EOFError, KeyboardInterrupt):
            return 0


def parse_args(argv):
    a = {"folders": [], "dry": False, "restore": False, "no_master": False, "update_all": False, "test": False}
    for x in argv:
        if x == "--dry-run":
            a["dry"] = True
        elif x == "--restore":
            a["restore"] = True
        elif x == "--no-master":
            a["no_master"] = True
        elif x == "--update-all":
            a["update_all"] = True
        elif x == "--test":
            a["test"] = True
        elif x in ("-h", "--help", "/?"):
            a["help"] = True
        elif x.startswith("--"):
            a.setdefault("unknown", []).append(x)
        else:
            a["folders"].append(x)
    return a


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.get("help"):
        print(__doc__)
        return 0
    cfg = C.load_config()
    if cfg.get("_config_error"):
        out(cfg["_config_error"], RED)
    ctx = Ctx(cfg, args)
    if not take_lock():
        print()
        out("ALREADY RUNNING - another MIRO CASE BOARD window is open.", GOLD)
        out("Let it finish, or close it, then try again.", GREY)
        return 1
    non_interactive = bool(args["folders"] or args["update_all"] or args["test"])
    if not non_interactive:
        C.banner()
    if args.get("unknown"):
        out("Unknown option(s): %s" % " ".join(args["unknown"]), RED)
        return 8
    try:
        flush_pending(ctx)
    except Exception:
        C.log_exc("flush_pending")
    if args["test"]:
        return test_connection(ctx)
    if args["update_all"]:
        fs = [v["folder"] for v in ctx.board_state().get("leads", {}).values() if v.get("folder") and os.path.isdir(v["folder"])]
        if not (ctx.token and ctx.board_id):
            out("Token or board URL missing - see README.txt.", RED)
            return 2 if not ctx.token else 3
        return run_builds(ctx, fs)
    if args["folders"]:
        if not args["dry"] and not ctx.token:
            out("No Miro token yet (README.txt steps 1-6) - drawing a preview instead.", YEL)
        if not args["dry"] and ctx.token and not ctx.board_id:
            out("No board URL set (menu 5 or miro_config.json) - drawing a preview instead.", YEL)
        dry = args["dry"] or not (ctx.token and ctx.board_id)
        code = run_builds(ctx, args["folders"], dry=dry)
        if dry and not args["dry"]:
            code = max(code, 2 if not ctx.token else 3)
        return code
    if cfg.get("_created"):
        out("First run: a blank miro_config.json was created next to this tool.", YEL)
        out("Open README.txt - it shows the 6 steps to get your Miro token (about 3 minutes).", YEL)
        print()
    return menu(ctx)


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        print()
        out("Stopped. Run again any time - nothing is duplicated.", YEL)
        code = 1
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
    except Exception:
        C.log_exc("main")
        print()
        out("MIRO CASE BOARD hit an unexpected problem and stopped.", RED)
        out("Nothing on the board was deleted. Details: logs\\case_board_%s.log" % time.strftime("%Y%m%d"), GREY)
        out(traceback.format_exc().strip().splitlines()[-1], GREY)
        code = 1
    sys.exit(code)
