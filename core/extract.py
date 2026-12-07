"""Pull call-ready facts out of downloaded filings.

Text layer first (pdfplumber); OCR (RapidOCR, pure pip) only for scanned pages of
the documents that matter (petitions, heirs affidavits, notices, inventories).
Text is cached in <lead>\\_text\\<pdf>.txt so a second pass costs nothing.
"""
import glob, html as _html, os, re

KEY_DOCS = re.compile(r"PETITION|AFFIDAVIT_OF_HEIR|HEIRS|NOTICE_TO_CREDITORS|NOTICE_OF_ADMIN|"
                      r"INVENTORY|LETTERS|ORDER_|OATH|DESIGNATION|WILL|JOINDER|CONSENT|"
                      r"NOTICE_OF_TRUST|DEED|LIS_PENDENS|COMPLAINT|SUMMONS|FINAL_JUDG|CERTIFICATE_OF_TITLE",
                      re.I)
OCR_DOCS = re.compile(r"PETITION_FOR_(?:SUMMARY|ADMIN|FORMAL|ANCILL)|PETITION_FOR_|AFFIDAVIT_OF_HEIR|INVENTORY|"
                      r"NOTICE_OF_ADMIN|NOTICE_OF_TRUST|DEED|LIS_PENDENS|COMPLAINT|FINAL_JUDG", re.I)
SKIP_DOCS = re.compile(r"DEATH_CERT|RECEIPT|UCR|CHECKLIST|CONFIDENTIAL", re.I)
_OCR = None


def _ocr_engine():
    global _OCR
    if _OCR is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _OCR = RapidOCR()
        except Exception:
            _OCR = False
    return _OCR


def pdf_text(path, ocr=True, max_ocr_pages=4, budget=None):
    """Text of a PDF (cached). budget: dict {'pages': n} shared across a lead."""
    folder, name = os.path.split(path)
    cache_dir = os.path.join(folder, "_text")
    cache = os.path.join(cache_dir, name + ".txt")
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(path):
        return open(cache, encoding="utf-8", errors="ignore").read()
    texts = []
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            for pg in pdf.pages[:25]:
                texts.append(pg.extract_text() or "")
    except Exception:
        texts = []
    eng = _ocr_engine() if ocr else False
    done_ocr = 0
    if eng:
        for i, t in enumerate(texts):
            body = re.sub(r"(Filing #.*|eFiled .*Page \d+|REDACT\w*|E-Filed.*)", "", t or "").strip()
            if len(body) > 120:
                continue
            if done_ocr >= max_ocr_pages or (budget is not None and budget.get("pages", 0) <= 0):
                break
            try:
                import numpy as np, pypdfium2 as pdfium
                doc = pdfium.PdfDocument(path)
                img = doc[i].render(scale=1.6).to_pil().convert('L')
                try:
                    res, _ = eng(np.array(img), use_cls=False)
                except TypeError:
                    res, _ = eng(np.array(img))
                texts[i] = (t or "") + "\n" + "\n".join(r[1] for r in (res or []))
                done_ocr += 1
                if budget is not None:
                    budget["pages"] = budget.get("pages", 0) - 1
            except Exception:
                break
    out = "\n\f\n".join(texts)
    try:
        os.makedirs(cache_dir, exist_ok=True)
        with open(cache, "w", encoding="utf-8") as f:
            f.write(out)
    except Exception:
        pass
    return out


# ------------------------------------------------------------------- patterns
PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?([2-9]\d{2})\)?[\s.-]?(\d{3})[\s.-](\d{4})(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DOD = [re.compile(r"died\s+on\s+(%s\s+\d{1,2},?\s+\d{4})" % MONTH, re.I),
       re.compile(r"died\s+on\s+(\d{1,2}/\d{1,2}/\d{2,4})", re.I),
       re.compile(r"date\s+of\s+death[:\s]+(%s\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4})" % MONTH, re.I),
       re.compile(r"died\s+.{0,60}?on\s+(%s\s+\d{1,2},?\s+\d{4})" % MONTH, re.I | re.S)]
PETITIONER = [re.compile(r"Petitioners?,\s+([A-Z][A-Za-z .,'\-&]{3,120}?),\s+alleges?", re.S),
              re.compile(r"Petitioners?,\s+([A-Z][A-Za-z .'\-]{3,80}?),\s+(?:as|individually)", re.S)]
PET_ADDR = re.compile(r"Petitioner'?s'?\s+address\s+is\s+(.{8,160}?)(?:,?\s+and\s+the\s+name|\.\s)", re.I | re.S)
DEC_ADDR = re.compile(r"(?:last\s+known\s+(?:residence\s+)?address|(?:decedent|deceased)'?s?\s+(?:last\s+)?(?:residence\s+)?address)\s+(?:was|is)\s+(.{8,160}?)(?:,?\s+and\s+(?:the|whose)|\.\s)", re.I | re.S)
LEE_STRAP = re.compile(r"\b\d{2}-\d{2}-\d{2}-[A-Z0-9]{2}-[A-Z0-9]{5}\.[A-Z0-9]{4}\b")
PARCEL = re.compile(r"(?:Parcel|STRAP|Folio|Account|Property\s+ID|PIN)\s*(?:No\.?|Number|#|ID)?[:\s]+([A-Z0-9][A-Z0-9\-\.]{7,30})", re.I)
FL_ADDR = re.compile(r"\b\d{1,6}\s+[A-Z0-9][A-Za-z0-9 .'\-]{2,40}?\s(?:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ln|Lane|Ct|Court|Blvd|Boulevard|Way|Cir|Circle|Pl|Place|Ter|Terrace|Pkwy|Hwy|Trl|Trail)\b\.?(?:,?\s*(?:Unit|Apt|#)\s*\w+)?,?\s+[A-Z][A-Za-z .]{2,30},?\s+(?:FL|Florida)\s+3\d{4}", re.I)
OR_BOOK = re.compile(r"Official\s+Records?\s+Book\s+\d+[^.\n]{0,40}?Page\s+\d+", re.I)
LAND_WORDS = re.compile(r"\b(vacant|acre|acres|acreage|lot\s+\d+|lots\s+\d+|tract|unimproved|land\s+only|parcel\s+of\s+land)\b", re.I)


def norm_phone(m):
    return "%s-%s-%s" % m.groups()


def section(text, start_pat, end_pat, maxlen=900):
    m = re.search(start_pat, text, re.I | re.S)
    if not m:
        return ""
    rest = text[m.end():]
    e = re.search(end_pat, rest, re.I | re.S)
    chunk = rest[:e.start()] if e else rest[:maxlen]
    chunk = re.sub(r"(Filing #.*|eFiled .*Page \d+|E-Filed.*)", " ", chunk)
    return re.sub(r"\s+", " ", chunk).strip()[:maxlen]


def parse_text(text):
    """Fields from the combined text of a lead's filings."""
    f = {}
    for p in DOD:
        m = p.search(text)
        if m:
            f["date_of_death"] = re.sub(r"\s+", " ", m.group(1)).strip()
            break
    for p in PETITIONER:
        m = p.search(text)
        if m:
            f["petitioner_name"] = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
            break
    m = PET_ADDR.search(text)
    if m:
        f["petitioner_address"] = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
    m = DEC_ADDR.search(text)
    if m:
        f["decedent_address"] = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
    f["beneficiaries_text"] = section(
        text, r"relationships?\s+to\s+(?:the\s+)?decedent[^\n]*", r"\n\s*\d\.\s+Venue|Venue\s+of\s+this|\n\s*4\.\s", 700)
    f["assets_text"] = section(
        text, r"(?:complete\s+list\s+of\s+the\s+assets|assets\s+in\s+this\s+estate|estimated\s+values?\s*:)",
        r"With\s+respect\s+to\s+claims|\n\s*9\.\s|creditors", 900)
    props = []
    for p in (LEE_STRAP, FL_ADDR, OR_BOOK):
        for m in p.finditer(text):
            v = re.sub(r"\s+", " ", m.group(0)).strip()
            if p is FL_ADDR:
                before = text[max(0, m.start() - 260):m.start()]
                around = text[max(0, m.start() - 160):m.end() + 160]
                if re.search(r"attorney|esq|bar\s+no|fbn|telephone|e-?mail|clerk|courthouse|"
                             r"P\.?A\.?\b|PLLC|law\s+(?:firm|office|group)", around, re.I):
                    continue
                if not re.search(r"property|located|homestead|real\s+estate|residence|address|parcel|"
                                 r"legal\s+description|situs|asset", before, re.I):
                    continue
            if v not in props:
                props.append(v)
    for m in PARCEL.finditer(text):
        v = m.group(1).strip(".-")
        if sum(ch.isdigit() for ch in v) >= 6 and v not in props:
            props.append(v)
    f["property_list"] = props[:15]
    f["homestead"] = bool(re.search(r"\bhomestead\b", text, re.I))
    f["real_property"] = bool(re.search(r"real\s+property|real\s+estate|homestead|condominium|\blot\s+\d", text, re.I))
    f["land_words"] = sorted({m.group(1).lower() for m in LAND_WORDS.finditer(text)})[:8]
    return f


def contacts_from_text(text, source_doc=""):
    """[{name, role, phone, email, address, source_doc}] - phones/emails with context."""
    out, seen = [], set()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        for m in PHONE.finditer(line):
            ph = norm_phone(m)
            if ph in seen:
                continue
            seen.add(ph)
            ctx = " ".join(l.strip() for l in lines[max(0, i - 4):i + 1])
            role = "attorney" if re.search(r"attorney|esq|bar\s+no|fbn|law|p\.?a\.?\b|pllc", ctx, re.I) else ""
            if re.search(r"clerk of court|courthouse|1700 monroe", ctx, re.I):
                role = "court"
            out.append({"name": "", "role": role, "phone": ph, "email": "", "address": "",
                        "source_doc": source_doc, "context": ctx[-160:]})
        for m in EMAIL.finditer(line):
            em = m.group(0).strip(".").lower()
            if em in seen:
                continue
            seen.add(em)
            ctx = " ".join(l.strip() for l in lines[max(0, i - 4):i + 1])
            role = "attorney" if re.search(r"attorney|esq|bar|fbn|law|notice@|service", ctx + em, re.I) else ""
            if re.search(r"clerk|leeclerk|courts?\.", em):
                role = "court"
            out.append({"name": "", "role": role, "phone": "", "email": em, "address": "",
                        "source_doc": source_doc, "context": ctx[-160:]})
    return out


# ----------------------------------------------------------------- html parties
def parties_from_html(h):
    """Rows of a 'parties' table: [{name, role, attorney, attorney_phone, dob}]."""
    m = re.search(r'<table[^>]*summary="case parties"[^>]*>(.*?)</table>', h or "", re.S | re.I)
    if not m:
        m = re.search(r"<table[^>]*>(?:(?!</table>).)*?<th[^>]*>\s*(?:Party\s+)?Name\s*</th>(?:(?!</table>).)*?"
                      r"(?:Connection|Party\s+Type|Role)(.*?)</table>", h or "", re.S | re.I)
    if not m:
        return []
    tbl = m.group(0)
    hdr = [re.sub(r"<[^>]+>|\s+", " ", x).strip().lower()
           for x in re.findall(r"<th[^>]*>(.*?)</th>", tbl, re.S | re.I)]
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.S | re.I):
        cells = [_html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
        if not cells or not cells[0]:
            continue
        row = dict(zip(hdr, cells))
        out.append({"name": row.get("name", cells[0]),
                    "role": row.get("connection") or row.get("party type") or row.get("role") or "",
                    "attorney": row.get("attorney", ""),
                    "attorney_phone": row.get("atty phone", "") or row.get("attorney phone", ""),
                    "dob": row.get("dob", "")})
    return out


def header_from_html(h):
    """Lee Matrix case header -> {ucn, case_type, status, filed, judge}."""
    m = re.search(r"Uniform Case Number</th>.*?<tbody>(.*?)</tbody>", h or "", re.S | re.I)
    if not m:
        return {}
    cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
             for c in re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S | re.I)]
    keys = ["ucn", "case_type", "status", "filed", "judge", "appear_by"]
    return dict(zip(keys, cells))


def lead_text(folder, ocr=True, max_pages_doc=4, max_pages_lead=30):
    """Combined text of the key documents in a lead folder, plus contacts."""
    budget = {"pages": max_pages_lead}
    pdfs = sorted(glob.glob(os.path.join(folder, "*.pdf")))
    key = [p for p in pdfs if KEY_DOCS.search(os.path.basename(p)) and not SKIP_DOCS.search(os.path.basename(p))]
    other = [p for p in pdfs if p not in key and not SKIP_DOCS.search(os.path.basename(p))]
    parts, contacts = [], []
    for p in key + other:
        use_ocr = ocr and bool(OCR_DOCS.search(os.path.basename(p)))
        t = pdf_text(p, ocr=use_ocr, max_ocr_pages=max_pages_doc, budget=budget)
        parts.append("=== %s ===\n%s" % (os.path.basename(p), t))
        contacts += contacts_from_text(t, os.path.basename(p))
    return "\n".join(parts), contacts, len(pdfs)
