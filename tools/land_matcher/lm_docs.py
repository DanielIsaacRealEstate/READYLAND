"""Lead folders -> facts the matcher needs (names, addresses, PR, heirs, attorney,
close-ready flags). Reads lead.json when the puller wrote one, and the filings'
text (cached in <lead>\\_text, the same cache the READYLAND core uses)."""
import os, re, sys
import lm_core as C

DOC_EXT = (".pdf", ".tif", ".tiff", ".jpg", ".png")
CASE_RE = re.compile(r"^(\d{2,4}-?[A-Z]{2}-?\d{3,7}[A-Z0-9-]*)__\d{2,3}_", re.I)
KEY_DOC = re.compile(r"PETITION|AFFIDAVIT_OF_HEIR|HEIRS|NOTICE_OF_ADMIN|NOTICE_TO_CRED|INVENTORY|LETTERS|ORDER|OATH|"
                     r"WILL|JOINDER|CONSENT|NOTICE_OF_TRUST|DEED|DISCHARGE|DISTRIBUT", re.I)
SKIP_DOC = re.compile(r"DEATH_CERT|RECEIPT|CHECKLIST|CONFIDENTIAL|CREDITOR_CLAIM|PROOF_OF_PUBLICATION|"
                      r"CERTIFICATE_OF_SERVICE|DESIGNATION_OF_E", re.I)
OCR_DOC = re.compile(r"PETITION_FOR|AFFIDAVIT_OF_HEIR|INVENTORY|NOTICE_OF_ADMIN|LETTERS|ORDER_OF_SUMMARY|NOTICE_OF_TRUST", re.I)
ADDR = re.compile(r"\b(\d{2,6}\s*(?:[NSEW]{1,2}\.?\s+)?(?:[A-Za-z0-9.'\-]+\s+){0,4}?(?:%s)\b\.?"
                  r"(?:\s*(?:Apt|Unit|Ste|#)\.?\s*[\w-]+)?[ ,]*(?:[A-Za-z .\n]{2,30},?\s*)?(?:[A-Z]{2}|Florida|"
                  r"[A-Z][a-z]+)?\.?\s*\d{5})" % C.STREET_TYPES, re.I)
ALIAS = re.compile(r"\b(?:a/k/a|aka|also\s+known\s+as|f/k/a|n/k/a)\s*:?\s+([A-Z][A-Za-z.'\-]+(?:\s+[A-Z][A-Za-z.'\-]+){1,4})")
STRAP = re.compile(r"\b(\d{2}-\d{2}-\d{2}-[A-Z0-9]{2}-[A-Z0-9]{5}\.[A-Z0-9]{4})\b")
LAKE_PID = re.compile(r"\b(\d{2}-\d{2}-\d{2}-\d{4}-[A-Z0-9]{3}-[A-Z0-9]{5})\b")


def is_lead_folder(d):
    try:
        names = os.listdir(d)
    except Exception:
        return False
    if "lead.json" in names or "LEAD_SUMMARY.md" in names:
        return True
    return any(n.lower().endswith(DOC_EXT) and CASE_RE.match(n) for n in names)


def find_runs():
    """[(label, path, n_leads)] - every folder that directly holds lead folders."""
    runs = []
    for root in C.leads_roots():
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted(d for d in dns if not d.startswith(("_", ".")))
            if dp.count(os.sep) - root.count(os.sep) > 4:
                dns[:] = []
                continue
            leads = [d for d in dns if is_lead_folder(os.path.join(dp, d))]
            if leads and not _in_scope(dp):
                dns[:] = [d for d in dns if d not in leads]
                continue
            if leads:
                lab = os.path.relpath(dp, os.path.dirname(root))
                if os.path.normcase(dp) == os.path.normcase(root):
                    lab += "  (loose lead folders)"
                runs.append((lab, dp, len(leads)))
                dns[:] = [d for d in dns if d not in leads]
    return runs


OUT_OF_SCOPE_SRC = ("LISTING", "ZILLOW", "REALTOR", "REDFIN", "LANDWATCH", "PERMIT", "BUYER", "STALE")


def _in_scope(path):
    """Markets are Lee + Lake only, and only person/court lead sources (not listings or buyer pulls)."""
    parts = [x.upper() for x in re.split(r"[\\/]+", path)]
    if any(any(k in x for k in OUT_OF_SCOPE_SRC) for x in parts):
        return False
    if "LEE PROBATE" in parts:
        return True
    if "LEADS" in parts:
        i = len(parts) - 1 - parts[::-1].index("LEADS")
        county = parts[i + 1] if i + 1 < len(parts) else ""
        return county in ("LEE", "LAKE")
    return True


def lead_folders(run_path):
    out = []
    for d in sorted(os.listdir(run_path)):
        p = os.path.join(run_path, d)
        if os.path.isdir(p) and not d.startswith(("_", ".")) and is_lead_folder(p):
            out.append(p)
    return out


_core_extract = None


def _core():
    global _core_extract
    if _core_extract is None:
        try:
            if C.ROOT not in sys.path:
                sys.path.insert(0, C.ROOT)
            from core import extract as ex
            _core_extract = ex
        except Exception:
            _core_extract = False
    return _core_extract


def pdf_text(path, ocr, budget):
    folder, name = os.path.split(path)
    cache = os.path.join(folder, "_text", name + ".txt")
    try:
        if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(path) - 1:
            return open(cache, encoding="utf-8", errors="ignore").read()
    except Exception:
        pass
    if not path.lower().endswith(".pdf"):
        return ""
    ex = _core()
    if ex:
        try:
            return ex.pdf_text(path, ocr=ocr and bool(OCR_DOC.search(name)), max_ocr_pages=3, budget=budget)
        except Exception:
            pass
    txt = ""
    try:
        from pypdf import PdfReader
        txt = "\n\f\n".join((pg.extract_text() or "") for pg in PdfReader(path).pages[:25])
    except Exception:
        try:
            from pdfminer.high_level import extract_text
            txt = extract_text(path, maxpages=25) or ""
        except Exception:
            txt = ""
    try:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "w", encoding="utf-8") as f:
            f.write(txt)
    except Exception:
        pass
    return txt


def docs_in(folder):
    return sorted(n for n in os.listdir(folder) if n.lower().endswith(DOC_EXT) and not n.endswith(".part"))


def read_lead(folder, ocr=True, ocr_pages=8):
    docs = docs_in(folder)
    lj = C.load_json(os.path.join(folder, "lead.json"), {})
    row = dict(lj.get("row") or {}) if isinstance(lj, dict) else {}
    info = dict(lj.get("info") or {}) if isinstance(lj, dict) else {}
    case = row.get("record_number", "")
    if not case:
        for n in docs:
            m = CASE_RE.match(n)
            if m:
                case = m.group(1).upper()
                break
    base = os.path.basename(folder)
    if not case and "__" in base:
        case = base.split("__", 1)[1]
    budget = {"pages": ocr_pages}
    key = [n for n in docs if KEY_DOC.search(n) and not SKIP_DOC.search(n)]
    texts = {}
    for n in key:
        try:
            texts[n] = pdf_text(os.path.join(folder, n), ocr, budget)
        except Exception:
            texts[n] = ""
    alltext = "\n".join("=== %s ===\n%s" % (n, t) for n, t in texts.items())
    if not row.get("subject_name"):
        ex = _core()
        if ex:
            try:
                f = ex.parse_text(alltext)
                for k in ("date_of_death", "petitioner_name", "petitioner_address"):
                    row.setdefault(k, f.get(k, ""))
                info.setdefault("assets_text", f.get("assets_text", ""))
                info.setdefault("beneficiaries_text", f.get("beneficiaries_text", ""))
                info.setdefault("decedent_address", f.get("decedent_address", ""))
                cons = []
                for n, t in texts.items():
                    cons += ex.contacts_from_text(t, n)
                att = [c for c in cons if c.get("role") == "attorney" and c.get("phone")]
                if att:
                    row["attorney_phone"] = att[0]["phone"]
                    row.setdefault("attorney", "(see filing)")
                row["phones"] = "; ".join(sorted({c["phone"] for c in cons if c.get("phone") and c.get("role") != "court"}))
                row["emails"] = "; ".join(sorted({c["email"] for c in cons if c.get("email")}))
            except Exception:
                pass
    subject = row.get("subject_name") or ""
    if not subject:
        for p in info.get("parties") or []:
            if re.search(r"decedent|deceased", p.get("role", ""), re.I):
                subject = p.get("name", "")
                break
    folder_name = base.split("__")[0].replace("_", " ")
    if not subject:
        subject = folder_name.title()
    names = [subject]
    if folder_name.upper() != subject.upper():
        names.append(folder_name.title())
    for m in ALIAS.finditer(alltext[:20000]):
        a = m.group(1).strip()
        if "\n" in a:
            continue
        at, st = a.upper().split(), subject.upper().split()
        if not st or not (at[0] == st[0] or (at[-1] == st[-1] and at[0][0] == st[0][0])):
            continue
        if len(at) >= 2 and a.upper() not in [x.upper() for x in names]:
            names.append(a)
    dec_addrs, party_addrs = [], []
    if info.get("decedent_address"):
        dec_addrs.append(info["decedent_address"])
    for m in ADDR.finditer(alltext):
        a = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
        before = alltext[max(0, m.start() - 260):m.start()]
        around = alltext[max(0, m.start() - 110):m.end() + 60]
        if re.search(r"1700\s+Monroe|2115\s+Second\s+St|Clerk", a + around[-80:], re.I):
            continue
        if re.search(r"attorney|esq|bar\s+no|fbn|\bP\.?A\.?\b|PLLC|law\s+(?:firm|office|group)|courthouse|"
                     r"telephone|e-?mail", around, re.I):
            continue
        if re.search(r"decedent|domicile|domiciled|resided|residence|last\s+known|post\s+office\s+address", before[-200:], re.I) \
                and not re.search(r"\b(?:petitioner|beneficiar\w*|son|daughter|wife|husband|spouse|child|brother|sister|"
                                  r"married\s+to|survived\s+by)\b", before[-80:], re.I):
            dec_addrs.append(a)
        else:
            party_addrs.append(a)
    if row.get("petitioner_address"):
        party_addrs.append(row["petitioner_address"])
    pids = sorted(set(STRAP.findall(alltext)) | set(LAKE_PID.findall(alltext)))
    up = " ".join(docs).upper()
    tx = alltext
    flags, score = [], 0
    letters = bool(re.search(r"LETTERS_OF_ADMIN|_LETTERS_|LETTERS_OF_CURATOR|LETTERS\.PDF|__\d+_LETTERS", up))
    summ_order = bool(re.search(r"ORDER_OF_SUMMARY|ORDER_SUMMARY_ADMIN|ORDER_FOR_SUMMARY|ORDER_GRANTING_SUMMARY|"
                                r"SUMMARY_ADMINISTRATION_ORDER", up)) or \
        bool(re.search(r"ORDER\s+OF\s+SUMMARY\s+ADMINISTRATION", " ".join(t for n, t in texts.items() if "ORDER" in n.upper()), re.I))
    pr_order = bool(re.search(r"ORDER_APPOINTING|ORDER_ADMITTING_WILL", up))
    discharged = bool(re.search(r"ORDER_OF_DISCHARGE|FINAL_DISCHARGE|ORDER_DISCHARGING|_DISCHARGE_ORDER", up))
    discharge_pet = (not discharged) and bool(re.search(r"PETITION_FOR_DISCHARGE|FINAL_ACCOUNTING|PLAN_OF_DISTRIBUTION", up))
    sale = bool(re.search(r"PETITION_TO_SELL|ORDER_AUTHORIZING_SALE|SALE_OF_REAL|AUTHORIZATION_TO_SELL", up))
    inventory = "INVENTORY" in up
    will = bool(re.search(r"_WILL|LAST_WILL|CODICIL", up))
    power_of_sale = bool(re.search(r"power\s+(?:of|to)\s+sel", tx, re.I))
    pr = row.get("petitioner_name", "")
    for p in info.get("parties") or []:
        if re.search(r"personal\s+rep", p.get("role", ""), re.I) and p.get("name") and p["name"] not in pr:
            pr = (pr + "; " + p["name"]).strip("; ")
    heirs = row.get("heirs", "") or info.get("beneficiaries_text", "")
    atty, aph = row.get("attorney", ""), row.get("attorney_phone", "")
    if summ_order:
        flags.append("SUMMARY ORDER ENTERED"); score += 40
    if letters:
        flags.append("LETTERS ISSUED"); score += 40
    if pr_order and not letters:
        flags.append("ORDER APPOINTING PR"); score += 25
    if pr:
        flags.append("PR NAMED"); score += 8
    if heirs:
        flags.append("HEIRS LISTED"); score += 6
    if atty and aph:
        flags.append("ATTORNEY + PHONE"); score += 6
    if power_of_sale:
        flags.append("POWER OF SALE MENTIONED"); score += 4
    if inventory:
        flags.append("INVENTORY FILED"); score += 2
    if sale:
        flags.append("SALE PETITION/ORDER ALREADY FILED")
    if discharged:
        flags.append("DISCHARGED (estate closed - check if land was distributed)"); score -= 20
    if discharge_pet:
        flags.append("DISCHARGE PETITION FILED (estate closing soon)")
    if will:
        flags.append("WILL ON FILE")
    return {
        "folder": folder, "case": case, "county": row.get("county") or _county_from_path(folder),
        "source": row.get("source") or "PROBATE", "subject": subject.strip(), "names": names,
        "record_type": row.get("record_type", ""), "filed": row.get("filed_date", ""),
        "dod": row.get("date_of_death", ""), "pr": pr, "pr_address": row.get("petitioner_address", ""),
        "heirs": heirs, "attorney": atty, "attorney_phone": aph,
        "phones": row.get("phones", ""), "emails": row.get("emails", ""),
        "dec_addrs": _dedupe(dec_addrs), "party_addrs": _dedupe(party_addrs), "pids_in_docs": pids,
        "close_ready": bool((summ_order or letters) and not discharged), "close_flags": flags, "close_score": score,
        "assets_text": (info.get("assets_text") or "")[:500], "docs": len(docs), "texts_read": len(texts),
    }


def _county_from_path(p):
    u = p.upper().replace("/", "\\")
    return "Lake" if "\\LAKE\\" in u else "Lee"


def _dedupe(xs):
    out, keys = [], set()
    for x in xs:
        k = C.addr_key(x) or x.upper()
        if k not in keys:
            keys.add(k)
            out.append(x)
    return out[:12]
