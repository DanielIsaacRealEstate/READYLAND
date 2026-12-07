# -*- coding: utf-8 -*-
"""Read one lead folder into a plain dict ("lead"). Never raises on missing data:
every gap becomes an empty field and, when useful, a warning string.

Reads (all optional): LEAD_SUMMARY.md, CONTACTS.csv, lead.json, CASE_BOARD.json
(your own overrides), the document filenames, and (if present) the MASTER_LEADS
row for the folder.
"""
import csv, glob, json, os, re
from cb_common import norm_key, log

DOC_EXT = (".pdf", ".tif", ".tiff", ".jpg", ".jpeg", ".png")
DOC_RE = re.compile(r"^(?P<case>.+?)__(?P<n>\d{1,3})_(?P<type>.+?)(?P<ext>\.[A-Za-z]{3,4})$")


def _s(x):
    return "" if x is None else str(x).strip()


def _read(path):
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
        except Exception:
            return ""
    return ""


def title_case_name(s):
    s = re.sub(r"[_]+", " ", s).strip()
    return s.title() if s.isupper() else s


def split_list(s):
    return [x.strip() for x in re.split(r"\s*;\s*", s or "") if x.strip()]


def rel_kind(text):
    """Classify a relationship word: spouse / child / sibling / grandchild / parent / pr / other."""
    t = (text or "").lower()
    if re.search(r"predeceas|deceased", t):
        return "predeceased"
    if re.search(r"spouse|wife|husband|surviving spouse", t):
        return "spouse"
    if re.search(r"grand", t):
        return "grandchild"
    if re.search(r"\bchild|\bson\b|\bdaughter|step-?child", t):
        return "child"
    if re.search(r"sibling|brother|sister", t):
        return "sibling"
    if re.search(r"parent|mother|father", t):
        return "parent"
    if re.search(r"personal rep|petitioner|executor|administrat|curator|guardian", t):
        return "pr"
    return "other"


def doc_label(doc_type):
    return re.sub(r"\s+", " ", doc_type.replace("_", " ")).strip()


def parse_summary(text, L):
    """Parse the LEAD_SUMMARY.md written by the pullers (tolerant of missing parts)."""
    sec = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        m = re.match(r"^#\s+(.*?)\s{2,}-\s{2,}(.*)$", line)
        if m:
            L.setdefault("subject", m.group(1).strip())
            continue
        if line.startswith("## "):
            sec = line[3:].strip().lower()
            continue
        m = re.search(r"\*\*Case / record:\*\*\s*(.*?)\s*(\||$)", line)
        if m:
            L["case_no"] = L.get("case_no") or m.group(1).strip()
            m2 = re.search(r"\*\*Type:\*\*\s*(.*?)\s*(\||$)", line)
            m3 = re.search(r"\*\*Filed:\*\*\s*(.*?)\s*(\||$)", line)
            m4 = re.search(r"\*\*Status:\*\*\s*(.*?)\s*(\||$)", line)
            if m2: L["record_type"] = L.get("record_type") or m2.group(1).strip()
            if m3: L["filed"] = L.get("filed") or m3.group(1).strip()
            if m4: L["status"] = L.get("status") or m4.group(1).strip()
            continue
        for key, fld in (("Date of death", "dod"), ("Decedent last address", "decedent_addr"),
                         ("Amount", "amount"), ("Flags", "flags_s")):
            m = re.match(r"^\*\*%s:\*\*\s*(.*)$" % re.escape(key), line)
            if m and m.group(1).strip() not in ("", "-"):
                L[fld] = L.get(fld) or m.group(1).strip()
        if sec.startswith("who to call"):
            m = re.match(r"^-\s+\*\*Petitioner / PR:\*\*\s*(.*)$", line)
            if m and "not found" not in m.group(1):
                L["petitioner"] = L.get("petitioner") or m.group(1).strip()
            m = re.match(r"^\s+-\s+address:\s*(.*)$", line)
            if m:
                L["petitioner_addr"] = L.get("petitioner_addr") or m.group(1).strip()
            m = re.match(r"^-\s+\*\*Attorney:\*\*\s*(.*)$", line)
            if m and "none listed" not in m.group(1):
                a = m.group(1).strip()
                ph = re.search(r"(\(?\d{3}\)?[\s.\-]*\d{3}[\s.\-]*\d{4})", a)
                if ph:
                    L["attorney_phone"] = L.get("attorney_phone") or ph.group(1)
                    a = a.replace(ph.group(1), "").strip()
                L["attorney"] = L.get("attorney") or a
            m = re.match(r"^-\s+\*\*Phones found:\*\*\s*(.*)$", line)
            if m and "none" not in m.group(1)[:5].lower():
                L["phones"] = L.get("phones") or split_list(m.group(1))
            m = re.match(r"^-\s+\*\*Emails found:\*\*\s*(.*)$", line)
            if m and not m.group(1).strip().lower().startswith("none"):
                L["emails"] = L.get("emails") or split_list(m.group(1))
        elif sec.startswith("heirs"):
            m = re.match(r"^-\s+(.*)$", line)
            if m and not m.group(1).lower().startswith("none listed"):
                L.setdefault("heirs_raw", []).append(m.group(1).strip())
            m = re.match(r"^From the petition:\s*_(.*)_\s*$", line)
            if m:
                L["beneficiaries_text"] = m.group(1)
        elif sec.startswith("property"):
            m = re.match(r"^-\s+(.*)$", line)
            if m and not m.group(1).lower().startswith("no parcel"):
                L.setdefault("property", []).append(m.group(1).strip())
            m = re.match(r"^Assets listed:\s*_(.*)_\s*$", line)
            if m:
                L["assets_text"] = m.group(1)


def parse_heir(s):
    """'NAME (relationship) - address'  ->  dict"""
    s = s.strip()
    addr = ""
    m = re.match(r"^(.*?)\s+-\s+(.+)$", s)
    if m and not re.search(r"\)\s*$", m.group(2)):
        s, addr = m.group(1), m.group(2)
    rel = ""
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", s)
    if m:
        s, rel = m.group(1), m.group(2)
    return {"name": s.strip(), "rel": rel.strip(), "addr": addr.strip(), "phone": "", "status": ""}


def read_contacts(path, L):
    rows = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                r = {(k or "").strip().lower(): _s(v) for k, v in r.items()}
                if r.get("name") or r.get("phone") or r.get("email"):
                    rows.append({k: r.get(k, "") for k in ("name", "role", "phone", "email", "address", "source_doc")})
    except Exception as e:
        L["warnings"].append("CONTACTS.csv unreadable (%s)" % e)
    return rows


def find_docs(folder):
    docs = []
    try:
        names = sorted(os.listdir(folder))
    except Exception:
        return docs
    for nm in names:
        p = os.path.join(folder, nm)
        if not os.path.isfile(p) or not nm.lower().endswith(DOC_EXT):
            continue
        m = DOC_RE.match(nm)
        if m:
            docs.append({"n": int(m.group("n")), "type": m.group("type"), "label": doc_label(m.group("type")),
                         "file": nm, "path": p, "case": m.group("case"), "url": ""})
        else:
            docs.append({"n": 0, "type": "OTHER", "label": doc_label(os.path.splitext(nm)[0]),
                         "file": nm, "path": p, "case": "", "url": ""})
    docs.sort(key=lambda d: (d["n"] or 999, d["file"]))
    for i, d in enumerate(docs, 1):
        if not d["n"]:
            d["n"] = i
    return docs


def county_source_from_path(folder):
    parts = [p for p in re.split(r"[\\/]+", os.path.abspath(folder)) if p]
    up = [p.upper() for p in parts]
    for i, p in enumerate(up):
        if p == "LEADS" and i + 2 < len(parts) and i > 0 and up[i - 1].startswith("READYLAND"):
            return parts[i + 1].upper(), parts[i + 2].upper()
    for i, p in enumerate(up):
        if p.endswith(" PROBATE") and i + 1 < len(parts) and up[i + 1] == "LEADS":
            return p.replace(" PROBATE", ""), "PROBATE"
    return "", ""


def load_lead(folder, master_row=None):
    """Returns a lead dict. Never raises."""
    folder = os.path.abspath(folder)
    L = {"folder": folder, "warnings": [], "sources": [], "docs": [], "contacts": [], "heirs": [],
         "property": [], "phones": [], "emails": [], "flags": [], "overrides": {}}
    if not os.path.isdir(folder):
        L["warnings"].append("folder not found: %s" % folder)
        L["subject"] = os.path.basename(folder)
        L["lead_key"] = norm_key(folder)
        return L
    base = os.path.basename(folder)
    # folder name:  SUBJECT__CASE  or just SUBJECT
    if "__" in base:
        subj, case = base.split("__", 1)
        L["subject"], L["case_no"] = title_case_name(subj), case.strip()
    else:
        L["subject"] = title_case_name(base)
    L["county"], L["source"] = county_source_from_path(folder)

    # lead.json (richest)
    try:
        jp = os.path.join(folder, "lead.json")
        if os.path.exists(jp):
            j = json.loads(_read(jp))
            row = j.get("row", j) if isinstance(j, dict) else {}
            info = j.get("info", {}) if isinstance(j, dict) else {}
            L["sources"].append("lead.json")
            for k_src, k_dst in (("subject_name", "subject"), ("record_number", "case_no"), ("record_type", "record_type"),
                                 ("filed_date", "filed"), ("date_of_death", "dod"), ("petitioner_name", "petitioner"),
                                 ("petitioner_address", "petitioner_addr"), ("attorney", "attorney"),
                                 ("attorney_phone", "attorney_phone"), ("amount", "amount"), ("status", "status"),
                                 ("url", "url")):
                if _s(row.get(k_src)):
                    L[k_dst] = _s(row.get(k_src))
            if _s(row.get("county")):
                L["county"] = _s(row["county"]).upper()
            if _s(row.get("source")):
                L["source"] = _s(row["source"]).upper()
            L["phones"] = split_list(_s(row.get("phones"))) or L["phones"]
            L["emails"] = split_list(_s(row.get("emails"))) or L["emails"]
            L["flags"] = split_list(_s(row.get("flags"))) or L["flags"]
            if _s(row.get("heirs")):
                L["heirs_raw"] = split_list(_s(row["heirs"]))
            if _s(row.get("property")):
                L["property"] = split_list(_s(row["property"]))
            if isinstance(info, dict):
                L["decedent_addr"] = _s(info.get("decedent_address")) or L.get("decedent_addr", "")
                L["assets_text"] = _s(info.get("assets_text"))
                L["beneficiaries_text"] = _s(info.get("beneficiaries_text"))
    except Exception as e:
        L["warnings"].append("lead.json unreadable (%s)" % e)

    # LEAD_SUMMARY.md fills what lead.json did not have
    try:
        sp = os.path.join(folder, "LEAD_SUMMARY.md")
        if os.path.exists(sp):
            L["sources"].append("LEAD_SUMMARY.md")
            tmp = {"warnings": L["warnings"]}
            parse_summary(_read(sp), tmp)
            for k, v in tmp.items():
                if k in ("warnings",):
                    continue
                if k == "flags_s":
                    if not L["flags"]:
                        L["flags"] = [x for x in re.split(r"\s*;\s*", v) if x]
                elif k in ("phones", "emails", "property"):
                    if not L[k]:
                        L[k] = v
                elif not L.get(k):
                    L[k] = v
        else:
            L["warnings"].append("no LEAD_SUMMARY.md (older folder) - using filenames and the master sheet only")
    except Exception as e:
        L["warnings"].append("LEAD_SUMMARY.md unreadable (%s)" % e)

    # CONTACTS.csv
    cp = os.path.join(folder, "CONTACTS.csv")
    if os.path.exists(cp):
        L["sources"].append("CONTACTS.csv")
        L["contacts"] = read_contacts(cp, L)

    # documents
    L["docs"] = find_docs(folder)
    if not L["docs"]:
        L["warnings"].append("no document files found in the folder")
    if not L.get("case_no") and L["docs"]:
        cs = [d["case"] for d in L["docs"] if d["case"]]
        if cs:
            L["case_no"] = max(set(cs), key=cs.count)

    # master row fills only empty fields
    if master_row:
        L["sources"].append("MASTER_LEADS row")
        m = {k: _s(v) for k, v in master_row.items() if v is not None}
        for k_src, k_dst in (("record_type", "record_type"), ("filed_date", "filed"), ("date_of_death", "dod"),
                             ("petitioner_name", "petitioner"), ("petitioner_address", "petitioner_addr"),
                             ("attorney", "attorney"), ("attorney_phone", "attorney_phone"), ("status", "status"),
                             ("amount", "amount"), ("url", "url")):
            if not L.get(k_dst) and m.get(k_src) and m.get(k_src) != "None":
                L[k_dst] = m[k_src]
        if not L.get("heirs_raw") and m.get("heirs") and m["heirs"] != "None":
            L["heirs_raw"] = split_list(m["heirs"])
        if not L["property"] and m.get("property") and m["property"] != "None":
            L["property"] = split_list(m["property"])
        if not L["phones"] and m.get("phones") and m["phones"] != "None":
            L["phones"] = split_list(m["phones"])
        if not L["flags"] and m.get("flags") and m["flags"] != "None":
            L["flags"] = split_list(m["flags"])
        if not L["county"] and m.get("county"):
            L["county"] = m["county"].upper()
        if not L["source"] and m.get("source"):
            L["source"] = m["source"].upper()
        if not L.get("subject_master") and m.get("subject_name") and m["subject_name"] != "None":
            L["subject"] = m["subject_name"]
    for k in ("dod", "petitioner", "petitioner_addr", "attorney", "attorney_phone", "amount", "url", "filed",
              "record_type", "status", "decedent_addr"):
        if L.get(k) in ("None", "none", "-"):
            L[k] = ""

    # heirs -> structured
    L["heirs"] = [parse_heir(h) for h in L.pop("heirs_raw", []) if h.strip()]
    # contacts with beneficiary/heir/spouse/child roles also count as heirs when none listed
    if not L["heirs"]:
        for c in L["contacts"]:
            k = rel_kind(c.get("role", ""))
            if k in ("spouse", "child", "sibling", "grandchild", "parent") or re.search(r"heir|beneficiar|devisee", c.get("role", ""), re.I):
                L["heirs"].append({"name": c["name"], "rel": c["role"], "addr": c.get("address", ""),
                                   "phone": c.get("phone", ""), "status": ""})
    # attach phones from contacts to heirs / PR by name
    for h in L["heirs"]:
        for c in L["contacts"]:
            if c.get("phone") and norm_key(c.get("name")) == norm_key(h["name"]):
                h["phone"] = h["phone"] or c["phone"]

    # your own overrides
    op = os.path.join(folder, "CASE_BOARD.json")
    if os.path.exists(op):
        try:
            ov = json.loads(_read(op))
            if isinstance(ov, dict):
                L["overrides"] = ov
                L["sources"].append("CASE_BOARD.json")
                for h in ov.get("heirs", []) or []:
                    if isinstance(h, dict) and h.get("name"):
                        hh = {"name": _s(h["name"]), "rel": _s(h.get("relationship") or h.get("rel")),
                              "addr": _s(h.get("address")), "phone": _s(h.get("phone")),
                              "status": _s(h.get("status")).upper(), "parent": _s(h.get("parent")),
                              "share": _s(h.get("share"))}
                        ex = [x for x in L["heirs"] if norm_key(x["name"]) == norm_key(hh["name"])]
                        if ex:
                            ex[0].update({k: v for k, v in hh.items() if v})
                        else:
                            L["heirs"].append(hh)
                for k_ov, k_dst in (("subject", "subject"), ("date_of_death", "dod"), ("petitioner", "petitioner"),
                                    ("case_no", "case_no")):
                    if _s(ov.get(k_ov)):
                        L[k_dst] = _s(ov[k_ov])
        except Exception as e:
            L["warnings"].append("CASE_BOARD.json is not valid JSON (%s) - ignored" % e)

    # docs: portal link per case, if the lead has one
    for d in L["docs"]:
        d["url"] = L.get("url", "")

    ck = norm_key(L.get("case_no")) or norm_key(base)
    L["lead_key"] = "%s|%s|%s" % (L["county"] or "?", L["source"] or "?", ck)
    return L
