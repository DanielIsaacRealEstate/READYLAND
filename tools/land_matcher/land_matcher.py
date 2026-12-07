#!/usr/bin/env python3
"""READYLAND LAND MATCHER - turn probate/court lead folders into the vacant land the
estate owns in Lee and Lake counties, FL.  Double-click 'LAND MATCHER.bat'.

CLI:  python land_matcher.py [--run PATH|ALL] [--min 100000] [--yes] [--fresh]
                             [--refresh-roll] [--no-live] [--limit N]
"""
import argparse, datetime, hashlib, logging, os, sys, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lm_core as C

VERSION = "1.0"
G, Y, R_, W, D = "\033[38;2;0;210;130m", "\033[38;2;255;210;80m", "\033[38;2;255;110;110m", "\033[0m", "\033[38;2;150;150;150m"


def banner():
    os.system("")
    try:
        if C.ROOT not in sys.path:
            sys.path.insert(0, C.ROOT)
        from core import banner as b
        b.main("LAND MATCHER  -  probate leads  ->  vacant land the estate owns (Lee + Lake)")
        return
    except Exception:
        pass
    print(G + "  " + "=" * 76)
    print("  READY LAND BUYERS  -  LAND MATCHER")
    print("  probate leads  ->  vacant land the estate owns (Lee + Lake)")
    print("  " + "=" * 76 + W)


def ask(prompt, default=""):
    try:
        v = input(Y + "  " + prompt + W + " ").strip()
    except EOFError:
        v = ""
    return v or default


def pick_run(runs):
    print()
    print(G + "  Lead runs found:" + W)
    for i, (lab, path, n) in enumerate(runs, 1):
        print("   %2d) %-62s %4d leads" % (i, lab[:62], n))
    print("    A) ALL of them")
    print("    Q) quit")
    while True:
        v = ask("Pick a run number, A for all, Q to quit [A]:", "A").upper()
        if v == "Q":
            return None
        if v == "A":
            return [p for _, p, _ in runs]
        if v.isdigit() and 1 <= int(v) <= len(runs):
            return [runs[int(v) - 1][1]]
        print(R_ + "  Type one of the numbers above, A or Q." + W)


def lead_sig(folder, roll_meta):
    h = hashlib.md5()
    try:
        for n in sorted(os.listdir(folder)):
            if n in ("PARCELS.md",) or n.startswith("_"):
                continue
            p = os.path.join(folder, n)
            h.update(("%s|%d|%d" % (n, os.path.getsize(p), int(os.path.getmtime(p)))).encode())
    except Exception:
        pass
    h.update(repr(roll_meta).encode())
    h.update(VERSION.encode())
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="")
    ap.add_argument("--min", type=int, default=0)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--refresh-roll", action="store_true")
    ap.add_argument("--no-live", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cfg = C.cfg()
    log = C.Log()
    banner()
    # single instance
    lock = os.path.join(C.STATE, "running.lock")
    if os.path.exists(lock) and time.time() - os.path.getmtime(lock) < 3 * 3600:
        try:
            pid = int(open(lock).read().strip() or 0)
        except Exception:
            pid = 0
        alive = False
        if pid:
            try:
                import ctypes
                h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid) if os.name == "nt" else None
                alive = bool(h) if os.name == "nt" else os.path.exists("/proc/%d" % pid)
            except Exception:
                alive = False
        if alive and pid != os.getpid():
            print(R_ + "\n  LAND MATCHER is already running in another window. Let it finish first." + W)
            return 9
    open(lock, "w").write(str(os.getpid()))
    try:
        return run(a, cfg, log)
    finally:
        try:
            os.remove(lock)
        except Exception:
            pass


def run(a, cfg, log):
    import lm_docs, lm_roll, lm_match, lm_out
    try:
        import scrapling  # noqa  (fetch layer; silence its per-request INFO lines)
    except Exception:
        pass
    logging.disable(logging.INFO)   # Scrapling logs every request at INFO - keep the console clean
    minv = a.min or int(cfg.get("min_value", 100000))
    # ---------------------------------------------------------- choose runs
    if a.run and a.run.upper() != "ALL":
        if not os.path.isdir(a.run):
            print(R_ + "  That folder does not exist: %s" % a.run + W)
            return 8
        folders = [a.run]
    else:
        runs = lm_docs.find_runs()
        if not runs:
            print(R_ + "  No lead folders found under: %s" % "; ".join(C.leads_roots()) + W)
            return 8
        if a.run.upper() == "ALL" or a.yes:
            folders = [p for _, p, _ in runs]
        else:
            folders = pick_run(runs)
            if not folders:
                return 0
            v = ask("Minimum just value for vacant land [%s]:" % format(minv, ","), str(minv)).replace(",", "").replace("$", "")
            if v.isdigit():
                minv = int(v)
    leads = []
    for f in folders:
        if lm_docs.is_lead_folder(f):
            leads.append(f)
        else:
            leads += lm_docs.lead_folders(f)
    if a.limit:
        leads = leads[:a.limit]
    if not leads:
        print(Y + "  0 lead folders in that run - nothing to match." + W)
        return 0
    print(G + "\n  %d lead folders  |  vacant land >= $%s  |  Lee + Lake" % (len(leads), format(minv, ",")) + W)
    # ---------------------------------------------------------- rolls
    rolls, metas = {}, {}
    for county in cfg.get("counties") or ["Lee", "Lake"]:
        try:
            metas[county] = lm_roll.ensure(county, log, force=a.refresh_roll)
            rolls[county] = lm_roll.Roll(county)
        except Exception as e:
            log.error(county, "tax roll", e)
            print(R_ + "  %s tax roll unavailable - %s will be skipped this run." % (county, county) + W)
    if not rolls:
        print(R_ + "  No tax roll could be loaded. Check the internet connection and run again." + W)
        return 3
    live = None
    if "Lee" in rolls and cfg.get("live_lee", True) and not a.no_live:
        import lm_live
        live = lm_live.LeeLive(log)
    # ---------------------------------------------------------- per lead
    sp = os.path.join(C.STATE, "results.json")
    state = C.load_json(sp, {})
    done = skipped = errs = 0
    t0 = time.time()
    try:
        for i, folder in enumerate(leads, 1):
            key = os.path.normcase(os.path.abspath(folder))
            name = os.path.basename(folder)
            try:
                sig = lead_sig(folder, {k: v.get("built_from") for k, v in metas.items()}) + str(minv)
                old = state.get(key)
                if old and old.get("sig") == sig and not a.fresh and os.path.exists(os.path.join(folder, "PARCELS.md")) == bool(old.get("md")):
                    skipped += 1
                    print(D + "  [%3d/%d] %-44s (unchanged - kept)" % (i, len(leads), name[:44]) + W)
                    continue
                lead = lm_docs.read_lead(folder, ocr=cfg.get("ocr", True), ocr_pages=int(cfg.get("ocr_max_pages_per_lead", 8)))
                parcels = lm_match.match_lead(lead, rolls, live, log)
                kept = lm_out.classify(parcels, minv, cfg.get("package_total", True))
                md = False
                if [p for p in parcels if p["confidence"] in ("HIGH", "MEDIUM")]:
                    tmp = os.path.join(folder, "PARCELS.md.part")
                    with open(tmp, "w", encoding="utf-8") as f:
                        f.write(lm_out.parcels_md(lead, parcels, minv, cfg.get("package_total", True)))
                    os.replace(tmp, os.path.join(folder, "PARCELS.md"))
                    md = True
                elif os.path.exists(os.path.join(folder, "PARCELS.md")):
                    os.remove(os.path.join(folder, "PARCELS.md"))
                state[key] = {"sig": sig, "lead": lead, "parcels": parcels, "md": md,
                              "at": datetime.datetime.now().isoformat(timespec="seconds")}
                C.atomic_json(sp, state)
                done += 1
                tag = (G + "%d vacant $%s+" % (len(kept), format(minv, ",")) + W) if kept else (D + "no vacant land match" + W)
                cr = (G + "CLOSE-READY" + W) if lead["close_ready"] else ""
                print("  [%3d/%d] %-44s %s %s" % (i, len(leads), name[:44], tag, cr))
            except KeyboardInterrupt:
                raise
            except Exception as e:
                errs += 1
                log.error(name, "match", e)
    except KeyboardInterrupt:
        print(Y + "\n  Stopped. Everything finished so far is saved - run again to continue." + W)
    finally:
        if live:
            live.close()
    # ---------------------------------------------------------- outputs (all leads ever matched)
    main_rows, low_rows, all_rows, case_rows = [], [], [], []
    for key, s in list(state.items()):
        lead, parcels = s.get("lead"), s.get("parcels") or []
        if not lead or not os.path.isdir(lead.get("folder", "")):
            continue
        try:
            rows = lm_out.rows_for(lead, parcels, minv, cfg.get("package_total", True))
            main_rows += rows
            lows = [p for p in parcels if p["confidence"] == "LOW" and p["vacant"] and (p.get("jv") or 0) >= minv]
            for p in lows:
                low_rows += lm_out.rows_for(lead, [dict(p, confidence="MEDIUM")], minv, False)
                low_rows[-1]["Confidence"] = "LOW"
            for p in parcels:
                all_rows.append({"Case #": lead["case"], "Decedent": lead["subject"], "Confidence": p["confidence"],
                                 "County": p["county"], "Parcel ID": p["parcel"], "Site address": p.get("site", ""),
                                 "Land use": "%s %s" % (p.get("uc", ""), p.get("land_use", "")), "Just value": p.get("jv") or 0,
                                 "Acres": p.get("acres", 0), "Owner on roll": p.get("owner_now") or p.get("owner_full", ""),
                                 "Match reasons": "; ".join(p["why"]), "Appraiser": p["appraiser_url"]})
            good = [p for p in parcels if p["confidence"] in ("HIGH", "MEDIUM")]
            case_rows.append({"Case #": lead["case"], "Decedent": lead["subject"],
                              "Close-ready": "YES" if lead["close_ready"] else "no", "Close flags": "; ".join(lead["close_flags"]),
                              "Vacant $%s+ matches" % format(minv, ","): len(rows),
                              "Best vacant value": max([r["Just value"] for r in rows] or [0]),
                              "Parcels matched (HIGH/MED)": len(good), "Names searched": "; ".join(lead["names"]),
                              "PR / petitioner": lead["pr"], "Attorney": lead["attorney"],
                              "Attorney phone": lead["attorney_phone"], "Lead folder": lead["folder"]})
        except Exception as e:
            log.error(key, "output row", e)
    case_rows.sort(key=lambda r: (-r["Best vacant value"], r["Case #"]))
    out = C.output_xlsx()
    try:
        written = lm_out.write_xlsx(out, main_rows, low_rows, all_rows, case_rows, minv)
    except Exception as e:
        log.error("LAND_MATCHES.xlsx", "write", e)
        written = ""
    # ---------------------------------------------------------- verdict
    cases_with = len({r["Case #"] for r in main_rows})
    cr_with = len({r["Case #"] for r in main_rows if r["Close-ready"] == "YES"})
    print()
    print(G + "  " + "=" * 76 + W)
    print(G + "  DONE in %ds.  %d leads matched now, %d unchanged, %d skipped on errors." % (time.time() - t0, done, skipped, errs) + W)
    print("  Cases with vacant land $%s+ (HIGH/MEDIUM): %d   |   of those close-ready: %d" % (format(minv, ","), cases_with, cr_with))
    print("  Land rows: %d main, %d possible (low confidence)" % (len(main_rows), len(low_rows)))
    if written and os.path.normcase(written) != os.path.normcase(out):
        print(Y + "  LAND_MATCHES.xlsx is open in Excel - saved this run as:\n    %s\n  Close Excel and run again to update the main file." % written + W)
    elif written:
        print("  Spreadsheet: %s" % written)
    print("  PARCELS.md was written into every lead folder with a match.  Log: %s" % log.path)
    if errs:
        print(Y + "  %d lead(s) were skipped on errors - see %s. Run again to retry them." % (errs, log.err_path) + W)
    print(G + "  " + "=" * 76 + W)
    if written and not a.yes and os.name == "nt":
        if ask("Open the spreadsheet now? (Y/N) [Y]:", "Y").upper().startswith("Y"):
            try:
                os.startfile(written)
            except Exception:
                pass
    return 4 if errs else 0


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        print("\n  Stopped.")
        code = 4
    except Exception as e:
        p = os.path.join(C.LOGS, "crash.txt")
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except Exception:
            pass
        print(R_ + "\n  LAND MATCHER hit a problem: %s: %s\n  Details saved to %s\n  Run it again; finished leads are kept." % (type(e).__name__, str(e)[:200], p) + W)
        code = 1
    sys.exit(code)
