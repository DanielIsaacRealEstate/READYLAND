"""lead.json + CONTACTS.csv + LEAD_SUMMARY.md for one subject folder."""
import csv, glob, json, os, re, time
from . import extract
from .paths import config

HEIR_ROLES = re.compile(r"beneficiar|heir|devisee|spouse|child|son|daughter|personal rep|petitioner|"
                        r"executor|trustee|guardian|curator|interested", re.I)


def _join(xs):
    out = []
    for x in xs:
        x = (x or "").strip()
        if x and x not in out:
            out.append(x)
    return "; ".join(out)


def enrich(folder, row, detail_html=None, ocr=None):
    """Fill empty row fields from the detail page + the filings. Returns (row, contacts, info)."""
    cfg = config()
    ocr = cfg.get("ocr", True) if ocr is None else ocr
    row = dict(row)
    parties = extract.parties_from_html(detail_html) if detail_html else []
    hdr = extract.header_from_html(detail_html) if detail_html else {}
    if hdr:
        row.setdefault("record_type", hdr.get("case_type", ""))
        if not row.get("record_type"):
            row["record_type"] = hdr.get("case_type", "")
        row["status"] = row.get("status") or hdr.get("status", "")
        row["filed_date"] = row.get("filed_date") or hdr.get("filed", "")
    text, contacts, ndocs = extract.lead_text(folder, ocr=ocr,
                                              max_pages_doc=min(int(cfg.get("ocr_max_pages_per_doc", 3)), 3),
                                              max_pages_lead=min(int(cfg.get("ocr_max_pages_per_lead", 8)), 12))
    f = extract.parse_text(text)
    # parties table first (structured), text second
    prs = [p for p in parties if re.search(r"personal rep|petitioner|executor|administrat", p["role"], re.I)]
    heirs = [p for p in parties if HEIR_ROLES.search(p["role"]) and not re.search(r"decedent|creditor", p["role"], re.I)]
    dec = [p for p in parties if re.search(r"decedent|deceased|ward", p["role"], re.I)]
    atty = [p for p in parties if p.get("attorney")]
    if not row.get("subject_name") and dec:
        row["subject_name"] = dec[0]["name"]
    if not row.get("petitioner_name"):
        row["petitioner_name"] = _join([p["name"] for p in prs]) or f.get("petitioner_name", "")
    if not row.get("petitioner_address"):
        row["petitioner_address"] = f.get("petitioner_address", "")
    if not row.get("attorney") and atty:
        row["attorney"] = _join([a["attorney"] for a in atty])
        row["attorney_phone"] = _join([a["attorney_phone"] for a in atty])
    if not row.get("date_of_death"):
        row["date_of_death"] = f.get("date_of_death", "")
    if not row.get("heirs"):
        hs = ["%s (%s)" % (h["name"], h["role"]) for h in heirs]
        row["heirs"] = _join(hs)
    props = list(f.get("property_list") or [])
    if f.get("decedent_address"):
        props.insert(0, "decedent last address: " + f["decedent_address"])
    if not row.get("property"):
        row["property"] = _join(props)
    # contacts: parties + text
    allc = []
    for p in parties:
        if re.search(r"creditor|obo|clerk", p["role"], re.I):
            continue
        allc.append({"name": p["name"], "role": p["role"], "phone": "", "email": "", "address": "",
                     "source_doc": "case page", "context": ""})
        if p.get("attorney"):
            allc.append({"name": p["attorney"], "role": "attorney for " + p["name"],
                         "phone": p.get("attorney_phone", ""), "email": "", "address": "",
                         "source_doc": "case page", "context": ""})
    if row.get("petitioner_address"):
        allc.append({"name": row.get("petitioner_name", ""), "role": "petitioner (address from petition)",
                     "phone": "", "email": "", "address": row["petitioner_address"],
                     "source_doc": "petition", "context": ""})
    allc += [c for c in contacts if c["role"] != "court"]
    phones = [c["phone"] for c in allc if c.get("phone")]
    emails = [c["email"] for c in allc if c.get("email")]
    row["phones"] = _join([row.get("phones", "")] + phones)
    row["emails"] = _join([row.get("emails", "")] + emails)
    flags = [x for x in (row.get("flags") or "").split("; ") if x]
    if f.get("homestead"):
        flags.append("HOMESTEAD_MENTIONED")
    if f.get("real_property") or props:
        flags.append("REAL_PROPERTY")
    if f.get("land_words"):
        flags.append("LAND_WORDS:" + ",".join(f["land_words"][:3]))
    pa = row.get("petitioner_address", "")
    if pa and re.search(r"\b(?!FL\b)[A-Z]{2}\s+\d{5}", pa) and not re.search(r"\bFL\b|Florida", pa):
        flags.append("OUT_OF_STATE_PETITIONER")
    if re.search(r"summary", row.get("record_type", ""), re.I):
        flags.append("SUMMARY_ADMIN")
    if not row.get("attorney"):
        flags.append("NO_ATTORNEY_LISTED")
    row["flags"] = _join(flags)
    row["docs"] = str(ndocs)
    row["folder_path"] = folder
    info = {"assets_text": f.get("assets_text", ""), "beneficiaries_text": f.get("beneficiaries_text", ""),
            "parties": parties, "decedent_address": f.get("decedent_address", "")}
    return row, allc, info


def write_files(folder, row, contacts, info=None):
    info = info or {}
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "lead.json"), "w", encoding="utf-8") as fh:
        json.dump({"row": row, "info": info}, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(folder, "CONTACTS.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["name", "role", "phone", "email", "address", "source_doc", "context"])
        w.writeheader()
        for c in contacts:
            w.writerow({k: c.get(k, "") for k in w.fieldnames})
    pdfs = sorted(os.path.basename(p) for p in glob.glob(os.path.join(folder, "*.pdf")))
    L = []
    L.append("# %s  -  %s %s" % (row.get("subject_name", "?"), row.get("county", ""), row.get("source", "")))
    L.append("")
    L.append("**Case / record:** %s  |  **Type:** %s  |  **Filed:** %s  |  **Status:** %s"
             % (row.get("record_number", ""), row.get("record_type", ""), row.get("filed_date", ""), row.get("status", "")))
    if row.get("date_of_death"):
        L.append("**Date of death:** %s" % row["date_of_death"])
    if info.get("decedent_address"):
        L.append("**Decedent last address:** %s" % info["decedent_address"])
    if row.get("amount"):
        L.append("**Amount:** %s" % row["amount"])
    L.append("**Flags:** %s" % (row.get("flags") or "-"))
    L.append("")
    L.append("## Who to call")
    L.append("- **Petitioner / PR:** %s" % (row.get("petitioner_name") or "not found"))
    if row.get("petitioner_address"):
        L.append("  - address: %s" % row["petitioner_address"])
    L.append("- **Attorney:** %s %s" % (row.get("attorney") or "none listed", row.get("attorney_phone") or ""))
    L.append("- **Phones found:** %s" % (row.get("phones") or "none - skip trace the petitioner"))
    L.append("- **Emails found:** %s" % (row.get("emails") or "none"))
    L.append("")
    L.append("## Heirs / beneficiaries")
    if row.get("heirs"):
        for h in row["heirs"].split("; "):
            L.append("- " + h)
    else:
        L.append("- none listed on the case page")
    if info.get("beneficiaries_text"):
        L.append("")
        L.append("From the petition: _%s_" % info["beneficiaries_text"][:600])
    L.append("")
    L.append("## Property")
    if row.get("property"):
        for p in row["property"].split("; "):
            L.append("- " + p)
    else:
        L.append("- no parcel/address stated in the filings read (check the property appraiser by name)")
    if info.get("assets_text"):
        L.append("")
        L.append("Assets listed: _%s_" % info["assets_text"][:800])
    L.append("")
    L.append("## Documents (%d)" % len(pdfs))
    for p in pdfs:
        L.append("- %s" % p)
    L.append("")
    L.append("_Built %s by READYLAND from the filings in this folder. Verify before relying on it._"
             % time.strftime("%Y-%m-%d %H:%M"))
    with open(os.path.join(folder, "LEAD_SUMMARY.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


def build(folder, row, detail_html=None, ocr=None):
    row, contacts, info = enrich(folder, row, detail_html, ocr)
    write_files(folder, row, contacts, info)
    return row
