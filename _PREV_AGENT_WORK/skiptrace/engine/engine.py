"""READYLAND engine: skiptrace_courtdocs

Scans every PDF in lead folders (text layer + Windows OCR for scans), pulls out
phones, emails, mailing addresses and named heirs/relatives with file + page,
optionally joins heirs to Florida voter-file phones, then writes:
  <lead>\\CONTACTS.csv, <lead>\\SKIPTRACE.md, <lead>\\skiptrace.json
  <root>\\SKIPTRACE_RESULTS.csv (one row per lead)
  MASTER_LEADS.xlsx row update (phones, emails, heirs, petitioner, attorney)

Standalone:  python engine.py --root "C:\\...\\leads" [--county Lee --state FL --source PROBATE]
             [--no-ocr] [--no-voters] [--master "C:\\...\\MASTER_LEADS.xlsx"] [--force]
Launcher:    python engine.py --job "...\\job.json"
"""
import argparse, csv, datetime, hashlib, json, os, re, sys, time, traceback
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from textlayer import pdf_pages  # noqa: E402
from extract import scan_page, digits, plausible_name, clean_name, ZIPLINE  # noqa: E402

DESK = os.path.join(os.path.expanduser("~"), "Desktop")
READYLAND_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, READYLAND_ROOT)
try:
    from core.paths import master_path as _mp, proxy_for as _proxy_for
    DEFAULT_MASTER = _mp()
except Exception:
    _proxy_for = None
    DEFAULT_MASTER = os.path.join(READYLAND_ROOT, "LEADS", "MASTER_LEADS.xlsx")
VOTER_DB_CANDIDATES = [os.path.join(HERE, "data", "fl_voters.sqlite"),
                       os.path.join(os.environ.get("LOCALAPPDATA", ""), "READYLAND", "data", "fl_voters.sqlite")]
ORG = re.compile(r"\b(n\.?a\.?|bank|capital|card|services?|associates|ltd|group|company|corp|inc|llc|funding|financial|hospital|center|care|behalf|recovery|credit|agency|department|insurance|mortgage|trust company|university|church|foundation|club|society|ministr|lending|loan|medical|health|clinic|properties|realty|title|law|firm|p\.?a\.?|pllc|holdings|partners|condominium|association|homeowners|apartments|county|city|state|united|national|american|first|federal|revenue|treasury)\b", re.I)
CASE_RE = re.compile(r"^(\d{2}-[A-Z]{2}-\d{4,7})__")
DEC_ADDR = re.compile(r"(?:last known (?:mailing )?address (?:was|is)|domiciled at|resided at|whose (?:last )?address (?:was|is))\s+([^\n]{5,90}(?:\n[^\n]{2,60})?)", re.I)


# ------------------------------------------------------------------ helpers
def name_key(n):
    t = [x for x in re.sub(r"[^A-Za-z ]", " ", n).upper().split() if x not in ("JR", "SR", "II", "III", "IV", "MR", "MRS", "MS", "DR")]
    return f"{t[0]}|{t[-1]}" if len(t) >= 2 else ""


def doctype(fname):
    m = re.sub(r"^.*?__\d+_", "", fname)
    return os.path.splitext(m)[0]


def find_leads(root):
    leads = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith("_") and d.lower() not in ("__pycache__",)]
        pdfs = [f for f in fns if f.lower().endswith(".pdf")]
        if pdfs:
            leads.append((dp, sorted(pdfs)))
    return leads


def load_cases_index(root):
    """Map case number -> info from any cases.json the probate puller left behind."""
    idx = {}
    for dp, dns, fns in os.walk(root):
        if "cases.json" in fns:
            try:
                d = json.load(open(os.path.join(dp, "cases.json"), encoding="utf-8"))
                for k, v in (d.get("cases") or {}).items():
                    idx[k] = v
            except Exception:
                pass
    return idx


# ------------------------------------------------------------------ per lead
def scan_lead(folder, pdfs, ocr=True, log=print):
    phones, emails, people = [], [], []
    dec_addr = ""
    pages_total = ocr_pages = 0
    for f in pdfs:
        p = os.path.join(folder, f)
        try:
            pages = pdf_pages(p, ocr=ocr)
        except Exception as e:
            log(f"   ! {f}: {e}")
            continue
        for (pno, text, how) in pages:
            pages_total += 1
            ocr_pages += how == "ocr"
            src = {"file": f, "page": pno, "doctype": doctype(f), "how": how}
            try:
                r = scan_page(text, src)
            except Exception as e:
                log(f"   ! {f} p{pno}: parse error {str(e)[:60]} - page skipped")
                continue
            phones += r["phones"]; emails += r["emails"]; people += r["people"]
            if not dec_addr:
                m = DEC_ADDR.search(text or "")
                if m:
                    z = ZIPLINE.search(m.group(1))
                    if z:
                        dec_addr = re.sub(r"\s+", " ", m.group(1)[:z.end()]).strip(" ,.")
    return {"phones": phones, "emails": emails, "people": people, "dec_addr": dec_addr,
            "pages": pages_total, "ocr_pages": ocr_pages}


def summarize(lead, raw, phone_leads, decedent, voters=None):
    """Turn raw hits into ranked contacts."""
    dkey = name_key(decedent)
    # ---- phones
    by = defaultdict(lambda: {"kinds": Counter(), "src": [], "near": Counter(), "snip": ""})
    for h in raw["phones"]:
        d = digits(h["phone"])
        b = by[d]
        b["kinds"][h["kind"]] += 1
        b["phone"] = h["phone"]
        if len(b["src"]) < 6:
            b["src"].append(f'{h["file"]} p{h["page"]}')
        if h["near_name"]:
            b["near"][h["near_name"]] += 1
        if not b["snip"] or h["kind"] in ("PARTY", "UNKNOWN", "PARTY?"):
            b["snip"] = h["snippet"][-160:]
    contacts = []
    attorney_phones = Counter()
    for d, b in by.items():
        k = b["kinds"]
        n_leads = len(phone_leads.get(d, ()))
        if k.get("PARTY"):
            cls = "PARTY"
        elif k.get("UNKNOWN") or k.get("PARTY?"):
            cls = "POSSIBLE"
        elif k.get("ATTORNEY"):
            cls = "ATTORNEY"
        elif k.get("FAX") and sum(k.values()) == k["FAX"]:
            cls = "FAX"
        else:
            cls = "OTHER_PRO"
        if cls in ("PARTY", "POSSIBLE") and n_leads >= 3:
            cls = "ATTORNEY" if k.get("ATTORNEY") else "OTHER_PRO"
        if cls == "ATTORNEY":
            attorney_phones[b["phone"]] += sum(k.values())
        contacts.append({"type": "phone", "value": b["phone"], "class": cls,
                         "person": b["near"].most_common(1)[0][0] if b["near"] else "",
                         "relationship": "", "address": "", "source": "; ".join(b["src"]),
                         "snippet": b["snip"], "seen_in_leads": n_leads})
    # ---- emails
    seen = set()
    for h in raw["emails"]:
        if h["email"] in seen:
            continue
        seen.add(h["email"])
        contacts.append({"type": "email", "value": h["email"], "class": "PARTY" if h["kind"] == "PERSONAL" else "ATTORNEY",
                         "person": h["near_name"], "relationship": "", "address": "",
                         "source": f'{h["file"]} p{h["page"]}', "snippet": h["snippet"][-160:], "seen_in_leads": 0})
    # ---- people
    ppl = {}
    for h in raw["people"]:
        nm = clean_name(h["name"])
        if nm.startswith("/s/"):
            continue
        k = name_key(nm)
        if not k or k == dkey or ORG.search(nm):
            continue
        p = ppl.setdefault(k, {"name": nm, "rels": Counter(), "addrs": Counter(), "src": []})
        if len(nm) > len(p["name"]):
            p["name"] = nm
        if h["relationship"]:
            p["rels"][h["relationship"].title()] += 1
        if h["address"] and ZIPLINE.search(h["address"]):
            p["addrs"][h["address"]] += 1
        if len(p["src"]) < 4:
            p["src"].append(f'{h["file"]} p{h["page"]}')
    # drop names that are clearly attorneys (appear next to attorney phones)
    atty_names = {name_key(c["person"]) for c in contacts if c["class"] == "ATTORNEY" and c["person"]}
    heirs = []
    for k, p in ppl.items():
        if k in atty_names:
            continue
        rels = [r for r, _ in p["rels"].most_common() if r.lower() not in ("grantee",)]
        rel = next((r for r in rels if r.lower() not in ("petitioner", "personal representative", "beneficiary", "trustee", "devisee", "heir")), rels[0] if rels else "")
        roles = [r for r in rels if r.lower() in ("petitioner", "personal representative", "trustee")]
        addr = p["addrs"].most_common(1)[0][0] if p["addrs"] else ""
        if not rel and not addr:
            continue
        heirs.append({"name": p["name"], "relationship": rel, "roles": roles, "address": addr, "source": "; ".join(p["src"]),
                      "weight": sum(p["rels"].values()) + 2 * sum(p["addrs"].values())})
    heirs.sort(key=lambda h: (-(1 if h["roles"] else 0), -h["weight"]))
    heirs = heirs[:25]
    # attach phones to heirs by near-name
    for c in contacts:
        if c["person"]:
            ck = name_key(c["person"])
            for h in heirs:
                if name_key(h["name"]) == ck:
                    c["relationship"] = h["relationship"]; c["address"] = h["address"]
    # ---- voter file
    vhits = []
    if voters:
        for h in heirs[:15]:
            for v in voters.person(h["name"], h["address"]):
                vhits.append((h, v))
        if raw["dec_addr"]:
            for v in voters.at_address(raw["dec_addr"]):
                vk = name_key(v["voter_name"])
                rel = "DECEDENT (old number)" if vk == dkey else "lives at decedent's address"
                vhits.append(({"name": v["voter_name"], "relationship": rel, "address": raw["dec_addr"]}, v))
        for h, v in vhits:
            for typ in ("phone", "email"):
                if v[typ]:
                    contacts.append({"type": typ, "value": v[typ], "class": "VOTER_FILE",
                                     "person": h["name"], "relationship": h.get("relationship", ""),
                                     "address": v["voter_addr"], "source": f'{v["source"]} ({v["why"]}, dob {v["dob"]})',
                                     "snippet": f'voter: {v["voter_name"]}', "seen_in_leads": 0})
    order = {"PARTY": 0, "VOTER_FILE": 1, "POSSIBLE": 2, "ATTORNEY": 3, "OTHER_PRO": 4, "FAX": 5}
    contacts.sort(key=lambda c: (order.get(c["class"], 9), c["type"]))
    return contacts, heirs, attorney_phones


CONTRACT_CONTACT_COLS = ["name", "role", "phone", "email", "address", "source_doc"]


def _merge_contract_contacts(folder, contacts, heirs):
    """Add our finds to the contract CONTACTS.csv (name,role,phone,email,address,source_doc) without duplicates."""
    p = os.path.join(folder, "CONTACTS.csv")
    rows = []
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8-sig", newline="") as f:
                rows = [r for r in csv.DictReader(f)]
        except Exception:
            rows = []
    keep = [r for r in rows if not str(r.get("role", "")).startswith("skiptrace:")]
    seen = {(r.get("phone", ""), r.get("email", ""), (r.get("name") or "").upper()) for r in keep}
    add = []
    for c in contacts:
        if c["class"] in ("FAX", "OTHER_PRO"):
            continue
        r = {"name": c["person"], "role": f'skiptrace:{c["class"].lower()}' + (f' ({c["relationship"]})' if c["relationship"] else ""),
             "phone": c["value"] if c["type"] == "phone" else "", "email": c["value"] if c["type"] == "email" else "",
             "address": c["address"], "source_doc": c["source"]}
        k = (r["phone"], r["email"], (r["name"] or "").upper())
        if k not in seen:
            seen.add(k); add.append(r)
    for h in heirs:
        r = {"name": h["name"], "role": "skiptrace:heir" + (f' ({h["relationship"]})' if h["relationship"] else ""),
             "phone": "", "email": "", "address": h["address"], "source_doc": h["source"]}
        k = ("", "", h["name"].upper())
        if k not in seen:
            seen.add(k); add.append(r)
    cols = list(dict.fromkeys(CONTRACT_CONTACT_COLS + [k for r in keep for k in r.keys() if k]))
    tmp = p + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(keep + add)
    os.replace(tmp, p)


def write_lead_outputs(folder, lead_name, case, contacts, heirs, raw, attorney_phones):
    _merge_contract_contacts(folder, contacts, heirs)
    with open(os.path.join(folder, "SKIPTRACE_CONTACTS.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["priority", "type", "value", "class", "person", "relationship", "address", "source (file + page)", "context", "seen_in_other_leads"])
        pr = {"PARTY": "1 CALL", "VOTER_FILE": "2 CALL", "POSSIBLE": "3 CHECK", "ATTORNEY": "4 ATTORNEY", "OTHER_PRO": "5 IGNORE", "FAX": "6 IGNORE"}
        for c in contacts:
            w.writerow([pr.get(c["class"], ""), c["type"], c["value"], c["class"], c["person"], c["relationship"], c["address"],
                        c["source"], c["snippet"], c["seen_in_leads"]])
        for h in heirs:
            w.writerow(["HEIR", "person", h["name"], "HEIR/PARTY", h["name"], h["relationship"] + (" / " + ", ".join(h["roles"]) if h["roles"] else ""),
                        h["address"], h["source"], "", ""])
    callable_ = [c for c in contacts if c["class"] in ("PARTY", "VOTER_FILE", "POSSIBLE")]
    md = [f"# Skip trace (court docs) - {lead_name}", f"Case: {case}   Scanned {raw['pages']} pages ({raw['ocr_pages']} OCR)   {datetime.datetime.now():%m/%d/%Y %H:%M}", ""]
    md.append("## Phones / emails found (party first, then voter file, then unconfirmed)")
    if callable_:
        for c in callable_:
            md.append(f"- **{c['value']}** ({c['class']}) {c['person']} {('- ' + c['relationship']) if c['relationship'] else ''}  _{c['source']}_")
    else:
        md.append("- No family phone printed in these filings. Use heir names + addresses below (voter file / Tracerfy / people-search).")
    if attorney_phones:
        md += ["", "## Estate attorney (can pass an offer to the PR)"] + [f"- {p}" for p, _ in attorney_phones.most_common(2)]
    md += ["", "## Heirs / parties found"]
    for h in heirs:
        md.append(f"- {h['name']} | {h['relationship']}{' / ' + ', '.join(h['roles']) if h['roles'] else ''} | {h['address'] or 'no address found'}  _{h['source']}_")
    if raw["dec_addr"]:
        md += ["", f"Decedent last address: {raw['dec_addr']}"]
    open(os.path.join(folder, "SKIPTRACE.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    json.dump({"case": case, "contacts": contacts, "heirs": heirs, "dec_addr": raw["dec_addr"]},
              open(os.path.join(folder, "skiptrace.json"), "w", encoding="utf-8"), indent=1)


# ------------------------------------------------------------------ master sheet
MASTER_COLS = ["county", "state", "source", "record_number", "record_type", "filed_date", "subject_name", "date_of_death",
               "petitioner_name", "petitioner_address", "attorney", "attorney_phone", "heirs", "property", "phones", "emails",
               "amount", "flags", "status", "folder_path", "url", "engine", "extra", "call_status", "notes", "assigned_to"]


def dkey(row):
    return f'{row.get("county","").upper()}|{row.get("source","").upper()}|{re.sub(r"[\s-]", "", row.get("record_number","")).upper()}'


def upsert_master(path, rows, log=print, overwrite_keys=("phones", "emails", "heirs", "attorney_phone", "flags")):
    """Fallback master writer (same dedupe rule as core). If Excel has the file open,
    rows are queued in <master>.pending.jsonl and written on the next run."""
    pend = path + ".pending.jsonl"
    rows = list(rows)
    if os.path.exists(pend):
        try:
            rows = [json.loads(l) for l in open(pend, encoding="utf-8") if l.strip()] + rows
        except Exception:
            pass
    def queue():
        with open(pend, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        log(f"MASTER file is open in Excel - {len(rows)} rows queued, they will be written next run")
        return False
    try:
        import openpyxl
    except ImportError:
        log("openpyxl missing; master not updated"); return False
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        if os.path.exists(path):
            wb = openpyxl.load_workbook(path)
            ws = wb["LEADS"] if "LEADS" in wb.sheetnames else wb.worksheets[0]
            hdr = [c.value for c in ws[1]]
        else:
            wb = openpyxl.Workbook(); ws = wb.active; ws.title = "LEADS"; ws.append(MASTER_COLS); hdr = list(MASTER_COLS)
    except PermissionError:
        return queue()
    for c in MASTER_COLS:
        if c not in hdr:
            hdr.append(c); ws.cell(row=1, column=len(hdr), value=c)
    col = {h: i + 1 for i, h in enumerate(hdr)}
    index = {}
    for r in range(2, ws.max_row + 1):
        row = {h: (ws.cell(r, col[h]).value or "") for h in ("county", "source", "record_number")}
        index[dkey(row)] = r
    for row in rows:
        k = dkey(row)
        r = index.get(k)
        if not r:
            r = ws.max_row + 1; index[k] = r
        for h, v in row.items():
            if h not in col or v in (None, "") or h in ("call_status", "notes", "assigned_to"):
                continue
            cur = ws.cell(r, col[h]).value
            if h in overwrite_keys or cur in (None, ""):
                ws.cell(r, col[h]).value = str(v)[:32000]
    tmp = path + ".tmp.xlsx"
    try:
        wb.save(tmp); os.replace(tmp, path)
    except PermissionError:
        try:
            os.remove(tmp)
        except Exception:
            pass
        return queue()
    if os.path.exists(pend):
        os.remove(pend)
    return True


# ------------------------------------------------------------------ run
def lead_sig(folder, pdfs):
    sig = []
    for f in pdfs:
        try:
            st = os.stat(os.path.join(folder, f)); sig.append(f"{f}:{st.st_size}:{int(st.st_mtime)}")
        except OSError:
            sig.append(f)
    return hashlib.sha1("|".join(sig).encode()).hexdigest()


def cached_scan(folder, pdfs, ocr, force, log):
    """Scan once; re-runs reuse _skiptrace_raw.json unless the PDFs changed (resume-safe)."""
    p = os.path.join(folder, "_skiptrace_raw.json")
    sig = lead_sig(folder, pdfs) + ("o" if ocr else "n")
    if not force and os.path.exists(p):
        try:
            d = json.load(open(p, encoding="utf-8"))
            if d.get("sig") == sig:
                return d["raw"], True
        except Exception:
            pass
    raw = scan_lead(folder, pdfs, ocr=ocr, log=log)
    tmp = p + ".tmp"
    json.dump({"sig": sig, "raw": raw}, open(tmp, "w", encoding="utf-8"))
    os.replace(tmp, p)
    return raw, False


class Breaker:
    """Stop hitting a site for the rest of the run after it blocks us twice."""
    def __init__(self):
        self.blocks = Counter(); self.notes = []
    def allowed(self, site):
        return self.blocks[site] < 2
    def hit(self, site, pg, log):
        if pg is not None and (pg.blocked or pg.error):
            self.blocks[site] += 1
            if self.blocks[site] == 2:
                msg = f"{site}: blocked/unreachable twice ({'bot wall' if pg.blocked else pg.error[:60]}) - skipped for the rest of this run"
                self.notes.append(msg); log("   ! " + msg)


def online_enrich(contacts, heirs, decedent, dec_addr, proxy, breaker, log, do_people):
    """Scrapling lookups. Never raises."""
    try:
        import weblookup as W
    except Exception as e:
        log(f"   online lookups unavailable: {e}"); return
    kw = {"proxy": proxy, "log": log}
    have = {name_key(c["person"]) for c in contacts if c["type"] == "phone" and c["class"] in ("PARTY", "VOTER_FILE")}
    # people-search sites for heirs that still have no phone
    if do_people:
        for h in heirs[:4]:
            if name_key(h["name"]) in have or not breaker.allowed("people-search"):
                continue
            t = h["name"].split()
            city = ""
            m = re.search(r",\s*([A-Za-z .'-]+?),?\s+(?:FL|Florida)\b", h["address"] or "")
            st = "FL"
            if m:
                city = m.group(1).strip()
            elif h["address"]:
                z = ZIPLINE.search(h["address"]); city, st = (z.group(1).strip(), z.group(2)) if z else ("", "FL")
            try:
                pages, phones = W.people_search(t[0], t[-1], city, st if len(st) == 2 else "FL", **kw)
            except Exception as e:
                log(f"   people-search error {h['name']}: {str(e)[:80]}"); continue
            for pg in pages:
                breaker.hit("people-search", pg, log)
            for p in phones:
                contacts.append({"type": "phone", "value": p, "class": "PEOPLE_SEARCH", "person": h["name"],
                                 "relationship": h["relationship"], "address": h["address"],
                                 "source": next((pg.url for pg in pages if pg.ok), ""), "snippet": "people-search result - verify name/age",
                                 "seen_in_leads": 0})
            time.sleep(4)
    # obituary: survivors sentence lists heirs + their cities
    if breaker.allowed("legacy.com"):
        try:
            pg, surv = W.obituary_survivors(decedent, **kw)
            breaker.hit("legacy.com", pg, log)
            parts = re.sub(r"[^A-Za-z ]", " ", decedent).split()
            if surv and pg and parts and parts[-1].lower() in pg.text.lower() and parts[0].lower() in pg.text.lower():
                contacts.append({"type": "note", "value": surv[:500], "class": "OBITUARY", "person": decedent, "relationship": "",
                                 "address": "", "source": pg.url, "snippet": "obituary survivors - heir names + cities", "seen_in_leads": 0})
        except Exception as e:
            log(f"   obituary lookup error: {str(e)[:80]}")
    # sunbiz: companies the petitioner / heirs run (business phone + address on the filing)
    if breaker.allowed("sunbiz"):
        for h in [x for x in heirs if x["roles"]][:1] or heirs[:1]:
            t = h["name"].split()
            try:
                pg, ents = W.sunbiz_officer(f"{t[-1]} {t[0]}", **kw)
                breaker.hit("sunbiz", pg, log)
                for e in ents[:5]:
                    if e["status"].upper().startswith("ACTIVE"):
                        contacts.append({"type": "note", "value": f'{e["entity"]} ({e["doc_number"]})', "class": "SUNBIZ",
                                         "person": h["name"], "relationship": h["relationship"], "address": "",
                                         "source": e["url"], "snippet": f'officer listed as {e["officer"]}', "seen_in_leads": 0})
            except Exception as ex:
                log(f"   sunbiz error: {str(ex)[:80]}")


def save_master(rows, master, log):
    """Core master (lock + queue-if-open) first; fallback writer if core is missing
    or a different master file was asked for (--master)."""
    if not rows:
        return
    try:
        if os.path.normcase(os.path.abspath(master)) != os.path.normcase(os.path.abspath(DEFAULT_MASTER)):
            raise ImportError("custom master path")
        from core import master as cm
        a, u, q = cm.upsert_many(rows)
        log(f"MASTER_LEADS.xlsx: {a} added, {u} updated" + (f", {q} queued (file open in Excel - saved next run)" if q else ""))
        return
    except ImportError:
        pass
    except Exception as e:
        log(f"core master failed ({str(e)[:80]}) - using fallback writer")
    ok = upsert_master(master, rows, log=log)
    if ok:
        log(f"Master sheet updated: {master}")


def run(root, county="Lee", state="FL", source="PROBATE", ocr=True, use_voters=True, master=DEFAULT_MASTER,
        force=False, progress=None, log=print, emit=None, limit=0, online=False, people=False, proxy=None):
    t0 = time.time()
    leads = find_leads(root)
    if limit:
        leads = leads[:limit]
    cases = load_cases_index(root)
    voters = None
    if use_voters:
        try:
            from voter_match import find_db
            voters = find_db(*VOTER_DB_CANDIDATES)
        except Exception as e:
            log(f"voter file unreadable ({str(e)[:80]}) - continuing without it")
        log(f"Voter file: {'ON - ' + voters.source if voters else 'not loaded (menu option: Load Florida voter file)'}")
    if proxy is None and _proxy_for:
        try:
            proxy = _proxy_for("skiptrace_courtdocs")
        except Exception:
            proxy = None
    if people and not proxy:
        log("People-search sites need a US home/ISP proxy (config.json proxy). No proxy set - trying anyway, will stop on first blocks.")
    log(f"{len(leads)} lead folders under {root}")
    raws, errors, interrupted = {}, [], False
    try:
        for i, (folder, pdfs) in enumerate(leads):
            if progress:
                progress(i, len(leads), os.path.basename(folder))
            if os.environ.get("ST_TEST_INTERRUPT_AFTER") and i >= int(os.environ["ST_TEST_INTERRUPT_AFTER"]):
                raise KeyboardInterrupt  # test hook: simulates Ctrl+C
            try:
                raw, reused = cached_scan(folder, pdfs, ocr, force, log)
                raws[folder] = raw
                log(f"[{i+1}/{len(leads)}] {os.path.basename(folder)}: {len(pdfs)} PDFs, {raw['pages']} pages" + (" (cached)" if reused else ""))
            except KeyboardInterrupt:
                raise
            except Exception as e:
                errors.append((folder, str(e)))
                log(f"[{i+1}/{len(leads)}] {os.path.basename(folder)}: ERROR {str(e)[:120]} - skipped")
    except KeyboardInterrupt:
        interrupted = True
        log("Stopped by user (Ctrl+C). Finished leads are saved; run again to resume.")
    phone_leads = defaultdict(set)
    for folder, raw in raws.items():
        for h in raw["phones"]:
            phone_leads[digits(h["phone"])].add(folder)
    results, master_rows = [], []
    breaker = Breaker()
    for folder, pdfs in leads:
        if folder not in raws:
            continue
        try:
            raw = raws[folder]
            m = next((CASE_RE.match(p) for p in pdfs if CASE_RE.match(p)), None)
            case = m.group(1) if m else ""
            info = cases.get(case, {})
            lead_json = {}
            lj = os.path.join(folder, "lead.json")
            if os.path.exists(lj):
                try:
                    lead_json = json.load(open(lj, encoding="utf-8-sig"))
                except Exception:
                    pass
            decedent = lead_json.get("subject_name") or info.get("decedent") or os.path.basename(folder).split("__")[0].replace("_", " ").title()
            contacts, heirs, atty = summarize(folder, raw, phone_leads, decedent, voters)
            if online and not interrupted:
                online_enrich(contacts, heirs, decedent, raw["dec_addr"], proxy, breaker, log, people)
            write_lead_outputs(folder, decedent, case, contacts, heirs, raw, atty)
            dedup = lambda xs: list(dict.fromkeys(xs))
            party = [c["value"] for c in contacts if c["type"] == "phone" and c["class"] == "PARTY"]
            vf = [c["value"] for c in contacts if c["type"] == "phone" and c["class"] == "VOTER_FILE"]
            ps = [c["value"] for c in contacts if c["type"] == "phone" and c["class"] == "PEOPLE_SEARCH"]
            poss = [c["value"] for c in contacts if c["type"] == "phone" and c["class"] == "POSSIBLE"]
            pemails = [c["value"] for c in contacts if c["type"] == "email" and c["class"] in ("PARTY", "VOTER_FILE")]
            petitioner = next((h for h in heirs if h["roles"]), heirs[0] if heirs else None)
            flags = []
            if party: flags.append("PHONE_FROM_COURT_DOCS")
            if vf: flags.append("PHONE_FROM_VOTER_FILE")
            if ps: flags.append("PHONE_FROM_PEOPLE_SEARCH")
            if any(h["address"] and not re.search(r"\b(FL|Florida)\b", h["address"]) for h in heirs):
                flags.append("OUT_OF_STATE_HEIR")
            if len(heirs) >= 3:
                flags.append("MULTIPLE_HEIRS")
            old_flags = [f for f in str(lead_json.get("flags", "")).split("; ") if f]
            row = {"county": lead_json.get("county") or county, "state": lead_json.get("state") or state,
                   "source": lead_json.get("source") or source, "record_number": lead_json.get("record_number") or case or os.path.basename(folder),
                   "subject_name": decedent,
                   "petitioner_name": petitioner["name"] if petitioner else "",
                   "petitioner_address": petitioner["address"] if petitioner else "",
                   "attorney_phone": "; ".join(p for p, _ in atty.most_common(2)),
                   "heirs": "; ".join(f'{h["name"]} ({h["relationship"] or "/".join(h["roles"]) or "party"}) - {h["address"]}' for h in heirs[:12]),
                   "phones": "; ".join(dedup(party + vf + ps + poss)), "emails": "; ".join(dedup(pemails)),
                   "flags": "; ".join(dedup(old_flags + flags)), "folder_path": folder,
                   "extra": json.dumps({"skiptrace": {"party_phones": dedup(party), "voter_phones": dedup(vf), "people_search_phones": dedup(ps),
                                                      "possible_phones": dedup(poss), "decedent_address": raw["dec_addr"], "pages": raw["pages"]}})}
            if info.get("status"):
                row["status"] = info["status"]
            master_rows.append(row)
            results.append({"lead": os.path.basename(folder), "case": case, "decedent": decedent,
                            "party_phones": len(dedup(party)), "voter_phones": len(dedup(vf)), "people_search_phones": len(dedup(ps)),
                            "possible_phones": len(dedup(poss)), "any_phone": int(bool(party or vf or ps or poss)),
                            "personal_emails": len(dedup(pemails)), "heirs_found": len(heirs),
                            "heirs_with_address": sum(1 for h in heirs if h["address"]), "phones": row["phones"],
                            "attorney_phone": row["attorney_phone"], "pages": raw["pages"], "ocr_pages": raw["ocr_pages"], "folder": folder})
            if emit:
                try:
                    emit(row)
                except Exception as e:
                    log(f"   emit failed for {case}: {str(e)[:80]}")
        except KeyboardInterrupt:
            interrupted = True; log("Stopped by user (Ctrl+C) while writing results."); break
        except Exception as e:
            errors.append((folder, str(e)))
            log(f"   ERROR writing results for {os.path.basename(folder)}: {str(e)[:120]} - skipped")
    if results:
        try:
            out_csv = os.path.join(root, "SKIPTRACE_RESULTS.csv")
            with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
                w.writeheader(); w.writerows(results)
            log(f"Per-lead results: {out_csv}")
        except PermissionError:
            log("SKIPTRACE_RESULTS.csv is open in Excel - not rewritten this time")
    if master and not emit:
        save_master(master_rows, master, log)
    s = {"leads": len(results), "lead_folders": len(leads),
         "with_party_phone": sum(1 for r in results if r["party_phones"]),
         "with_voter_phone": sum(1 for r in results if r["voter_phones"]),
         "with_people_search_phone": sum(1 for r in results if r["people_search_phones"]),
         "with_party_or_voter_phone": sum(1 for r in results if r["party_phones"] or r["voter_phones"]),
         "with_any_phone": sum(1 for r in results if r["any_phone"]),
         "with_personal_email": sum(1 for r in results if r["personal_emails"]),
         "with_heirs": sum(1 for r in results if r["heirs_found"]),
         "with_heir_address": sum(1 for r in results if r["heirs_with_address"]),
         "with_attorney_phone": sum(1 for r in results if r["attorney_phone"]),
         "errors": len(errors), "interrupted": interrupted, "site_blocks": breaker.notes, "seconds": round(time.time() - t0)}
    try:
        json.dump(s, open(os.path.join(root, "SKIPTRACE_SUMMARY.json"), "w"), indent=1)
    except Exception:
        pass
    log("SUMMARY " + json.dumps(s))
    return s


def exit_code(s):
    if s.get("interrupted") or (s.get("errors") and s.get("leads")):
        return 4
    if s.get("errors") and not s.get("leads"):
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job"); ap.add_argument("--root")
    ap.add_argument("--county", default="Lee"); ap.add_argument("--state", default="FL"); ap.add_argument("--source", default="PROBATE")
    ap.add_argument("--no-ocr", action="store_true"); ap.add_argument("--no-voters", action="store_true")
    ap.add_argument("--master", default=DEFAULT_MASTER); ap.add_argument("--no-master", action="store_true")
    ap.add_argument("--force", action="store_true"); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--online", action="store_true", help="obituary + Sunbiz lookups through Scrapling")
    ap.add_argument("--people", action="store_true", help="also try people-search sites (needs US proxy)")
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--load-voters")
    a = ap.parse_args()
    if a.load_voters:
        from voter_index import build
        out = VOTER_DB_CANDIDATES[0]; os.makedirs(os.path.dirname(out), exist_ok=True)
        build(a.load_voters.strip('"'), out); return 0
    if a.job:
        return run_job(a.job)
    if not a.root:
        ap.error("--root or --job required")
    root = a.root.strip().strip('"')
    if not os.path.isdir(root):
        print(f"Folder not found: {root}"); return 3
    s = run(root, a.county, a.state, a.source, ocr=not a.no_ocr, use_voters=not a.no_voters,
            master=None if a.no_master else a.master, force=a.force, limit=a.limit,
            online=a.online or a.people, people=a.people, proxy=a.proxy,
            progress=lambda d, t, m: print(f"@@PROGRESS {d}/{t} {m}", flush=True))
    return exit_code(s)


def run_job(job_path):
    job_data = json.load(open(job_path, encoding="utf-8-sig"))
    rl = job_data.get("readyland_root") or READYLAND_ROOT
    sys.path.insert(0, rl)
    inputs = job_data.get("inputs", {}) or {}
    mode = job_data.get("mode", "folder")
    try:
        from core.job import Job
        job = Job(job_path)
        log, prog, fin = job.log, job.progress, job.finish
        _wm = not os.environ.get("ST_TEST_NO_CORE_MASTER")
        emit = lambda row: job.emit_lead(row, enrich=False, write_master=_wm)   # keep our CONTACTS.csv / LEAD_SUMMARY untouched
    except Exception:
        run_dir = job_data.get("run_dir") or os.path.dirname(job_path)
        os.makedirs(run_dir, exist_ok=True)
        def log(m):
            print(m, flush=True)
            with open(os.path.join(run_dir, "run.log"), "a", encoding="utf-8") as f: f.write(m + "\n")
        def prog(d, t, m=""):
            with open(os.path.join(run_dir, "events.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": "progress", "done": d, "total": t, "msg": m}) + "\n")
        def emit(row):
            with open(os.path.join(run_dir, "leads.jsonl"), "a", encoding="utf-8") as f: f.write(json.dumps(row) + "\n")
        def fin(code, summary=""):
            json.dump({"code": code, "summary": summary}, open(os.path.join(run_dir, "result.json"), "w")); return code
    try:
        if mode == "load_voters":
            from voter_index import build
            src = (inputs.get("path") or "").strip().strip('"')
            if not os.path.exists(src):
                log(f"File/folder not found: {src}"); return fin(3, "voter file path not found")
            out = VOTER_DB_CANDIDATES[0]; os.makedirs(os.path.dirname(out), exist_ok=True)
            build(src, out); return fin(0, "Florida voter file loaded")
        folder = (inputs.get("folder") or "").strip().strip('"')
        roots = [folder] if folder else []
        if not roots:
            try:
                from core.paths import config
                cfg = config()
                roots = [cfg.get("leads_root")] + list(cfg.get("legacy_lead_dirs") or [])
            except Exception:
                roots = [job_data.get("leads_root")]
        roots = [r for r in roots if r and os.path.isdir(r)]
        if not roots:
            log(f"Folder not found: {folder}"); return fin(3, "folder not found")
        total = {}
        for r in roots:
            s = run(r, inputs.get("county") or "Lee", inputs.get("state") or "FL", inputs.get("source") or "PROBATE",
                    ocr=not inputs.get("no_ocr"), use_voters=True, master=job_data.get("master_path") or DEFAULT_MASTER,
                    progress=prog, log=log, emit=emit, limit=int(job_data.get("limit") or 0),
                    online=bool(inputs.get("online")) or mode == "online", people=bool(inputs.get("people")) or mode == "online",
                    proxy=job_data.get("proxy"), force=bool(inputs.get("force")))
            for k, v in s.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    total[k] = total.get(k, 0) + v
                elif isinstance(v, bool):
                    total[k] = total.get(k, False) or v
            if s.get("interrupted"):
                break
        msg = (f"{total.get('leads',0)} leads scanned: {total.get('with_party_or_voter_phone',0)} with a family phone "
               f"(court docs or voter file), {total.get('with_any_phone',0)} with any non-attorney phone, "
               f"{total.get('with_heir_address',0)} with heir addresses, {total.get('errors',0)} errors")
        return fin(exit_code(total), msg)
    except KeyboardInterrupt:
        log("Stopped by user. Run again to resume."); return fin(4, "stopped by user")
    except Exception:
        log(traceback.format_exc()); return fin(1, "crashed - see run.log")


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except KeyboardInterrupt:
        print("Stopped by user. Run again to resume."); sys.exit(4)
