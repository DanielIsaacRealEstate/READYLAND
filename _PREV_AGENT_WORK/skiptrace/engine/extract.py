"""Court-document skip-trace extractor (deterministic, no AI).

Finds phones, emails, mailing addresses and named heirs/relatives in court PDFs,
tags every hit with file + page, and separates party contacts from
attorney / creditor / clerk noise.
"""
import os, re
from collections import defaultdict

# ---------------------------------------------------------------- patterns
PHONE = re.compile(r"(?<![\d/#.§-])(?:\+?1[\s.\-]?)?(?:\(\s*([2-9]\d{2})\s*\)\s*|([2-9]\d{2})[\s.\-]{1,3})([2-9]\d{2})[\s.\-]{1,3}(\d{4})(?![\d-])")
PHONE_BARE = re.compile(r"(?i)(?:phone|tel|telephone|cell|mobile|ph)\.?\s*(?:no\.?|#|number)?\s*[:#]?\s*([2-9]\d{2})([2-9]\d{2})(\d{4})(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.(?:com|net|org|edu|gov|us|info|biz|co|me|law|estate|io|legal|email|mail)\b", re.I)
ZIPLINE = re.compile(r"\b([A-Z][A-Za-z.\-' ]{1,30}?),?\s+(AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|PR|Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|Puerto Rico)\.?,?\s+(\d{5})(?:-\d{4})?\b")
STREET = re.compile(r"^\s*(?:\d{1,6}[A-Z]?\s+[A-Za-z0-9 .#'&/\-]{3,60}|P\.?\s*O\.?\s*Box\s+\d+[^\n]{0,30})", re.I)
REL_WORDS = r"(?:surviving\s+)?(?:spouse|wife|husband|widow(?:er)?|son|daughter|step-?son|step-?daughter|child|children|grand(?:son|daughter|child)|great[- ]grand\w+|brother|sister|half[- ](?:brother|sister)|sibling|nephew|niece|mother|father|parent|aunt|uncle|cousin|son-in-law|daughter-in-law|heir|devisee|beneficiary|grantee|trustee|personal representative|petitioner|co-petitioner)"
REL = re.compile(r"\b" + REL_WORDS + r"\b", re.I)

PRO_CTX = re.compile(r"(attorney|attorneys|esq\b|esquire|florida bar|bar no|bar number|law firm|law office|law group|\blaw\b|legal|p\.\s?a\.|\bpa\b|\bpllc\b|\bllp\b|\bp\.l\.\b|counsel|paralegal|fax|facsimile|claimant|authorized representative|collection|recovery|credit|bank|n\.a\.|mortgage|servic|hospital|health|medical|rehab|hospice|nursing|medicaid|ahca|agency|department|internal revenue|insurance|clerk|court|judge|postal|post office|funeral|cremation|realt|properties|title co|company|corporation|\binc\b|\bllc\b|association|condominium|\bhoa\b|utility|county|city of|state of|federal|medicare|social security|pharmacy|doctor|physician|m\.d\.)", re.I)
PARTY_CTX = re.compile(r"(petitioner|personal representative|beneficiar|heir|surviving|spouse|son\b|daughter|sister|brother|nephew|niece|grand(?:son|daughter)|pro se|self[- ]represented|cell|mobile|home phone|my phone|i can be reached|residing at|whose address)", re.I)
ATTY_FOR = re.compile(r"attorneys?\s+for\s+(?:the\s+)?(?:petitioners?|personal representatives?|estate|beneficiar\w*|objector|claimant|surviving spouse|[A-Z][\w.\- ]{2,40})", re.I)
STRONG_PRO = re.compile(r"(florida bar|bar no|bar number|fbn|\besq|esquire|law firm|law office|law group|\blaw\b|p\.\s?a\.|\bpllc\b|\bllp\b|\bp\.l\.|attorneys?\b|ttorney|ttomey|counsel|claimant|authorized representative|probaterecovery|postal|realt|properties|\bmls\b|ml#|title group|title company|notice id|advertis|newspaper|breeze|news-press|publication)", re.I)
ATTY_MARK = re.compile(r"(florida bar|bar no|bar number|fbn|\besq|esquire|law firm|law office|law group|\blaw\b|p\.\s?a\.|\bpllc\b|attorneys?\b|ttorney|counsel)", re.I)
TOLLFREE = {"800", "833", "844", "855", "866", "877", "888"}
FAX_BEFORE = re.compile(r"(fax|facsimile|\bax|f)\s*[:#.]?\s*$", re.I)
PERSONAL_DOMAINS = {"gmail.com", "yahoo.com", "aol.com", "hotmail.com", "outlook.com", "icloud.com", "me.com", "mac.com", "live.com", "msn.com", "comcast.net", "att.net", "bellsouth.net", "verizon.net", "charter.net", "sbcglobal.net", "cox.net", "earthlink.net", "protonmail.com", "proton.me", "ymail.com", "rocketmail.com", "embarqmail.com", "centurylink.net", "frontier.com", "windstream.net", "optonline.net", "juno.com", "netzero.net", "q.com", "roadrunner.com", "twc.com", "rr.com", "mail.com", "gmx.com", "zoho.com", "hotmail.co.uk", "yahoo.co.uk"}
NAME_STOP = re.compile(r"\b(court|county|florida|circuit|judicial|division|probate|estate|deceased|decedent|petition|order|notice|clerk|page|filed|file no|case|address|name|relationship|birth|minor|trust|trustee of|state|united|department|bank|llc|inc|attorney|esq|bar|law|section|statute|exhibit|signed|dated|telephone|email|e-mail|fax|phone|suite|street|avenue|road|drive|boulevard|box|personal|representative|petitioner|beneficiar|interest|creditor|claim|amount|total|none|n/a|unknown|same|above|deceased|homestead|property|plaintiff|defendant|in re|the|and|of|for|to)\b", re.I)
NAME_LINE = re.compile(r"^\s*([A-Z][A-Za-z'.\-]+(?:\s+(?:[A-Z][A-Za-z'.\-]*|de|del|la|van|von|da|di|le)){1,4}(?:,?\s+(?:Jr\.?|Sr\.?|II|III|IV))?)\s*(?:,|$|a/k/a|n/k/a|f/k/a)", re.M)
SLASH_S = re.compile(r"/s/\s*([A-Z][A-Za-z'.\- ]{3,40})")


def norm_phone(a, b, c):
    return f"({a}) {b}-{c}"


def digits(p):
    return re.sub(r"\D", "", p)[-10:]


def clean_name(n):
    n = re.sub(r"\s+", " ", n).strip(" ,.;:-")
    n = re.sub(r"\s+(a/k/a|n/k/a|f/k/a).*$", "", n, flags=re.I)
    return n


def plausible_name(n):
    n = clean_name(n)
    toks = n.replace(",", " ").split()
    if not 2 <= len(toks) <= 6:
        return False
    if NAME_STOP.search(n):
        return False
    if any(ch.isdigit() for ch in n):
        return False
    if sum(1 for t in toks if len(t.strip(".")) >= 2) < 2:
        return False
    return True


# ---------------------------------------------------------------- per page
def scan_page(text, src):
    """Return dict with phones/emails/people found on one page. src = {file, page, doctype}."""
    out = {"phones": [], "emails": [], "people": []}
    if not text:
        return out
    t = text.replace("\r", "")
    t = re.sub(r"\n[ \t]*(?=\n)", "", t)  # drop blank lines (some e-filed PDFs pad every line)
    # ---- phones
    hits = []
    for m in PHONE.finditer(t):
        g = m.groups()
        hits.append((m, g[0] or g[1], g[2], g[3]))
    for m in PHONE_BARE.finditer(t):
        hits.append((m, *m.groups()))
    for m, a, b, c in hits:
        if a == "555" or b == "555":
            continue
        before = t[max(0, m.start() - 260):m.start()]
        after = t[m.end():m.end() + 60]
        near_before = t[max(0, m.start() - 18):m.start()]
        if FAX_BEFORE.search(near_before) or re.match(r"[ \t]*(?:\((?:fax|facsimile|f)\)|(?:fax|facsimile)\b(?![ \t]*[:#.]))", after, re.I):
            kind = "FAX"
        else:
            bclean = ATTY_FOR.sub(" ", before)
            wide = bclean[-220:] + " " + after[:40]
            close = bclean[-90:]
            strong = STRONG_PRO.search(before[-220:] + " " + after[:60])
            pro = bool(PRO_CTX.search(wide)) or a in TOLLFREE
            party_close = bool(PARTY_CTX.search(close)) and not STRONG_PRO.search(close)
            office_line = bool(re.match(r"[^\n]{0,30}\n?[^\n]{0,6}(?:\b|\s)(fax|facsimile|ax:)", after, re.I))  # a fax next to it = an office
            if office_line or a in TOLLFREE or (strong and not party_close):
                kind = "ATTORNEY" if ATTY_MARK.search(before[-220:]) and a not in TOLLFREE else "PRO"
            elif party_close:
                kind = "PARTY"
            elif pro:
                kind = "PRO"
            elif PARTY_CTX.search(wide):
                kind = "PARTY?"
            else:
                kind = "UNKNOWN"
        # nearest name before the phone (same block)
        near = ""
        for ln in reversed(before.split("\n")[-7:]):
            mm = SLASH_S.search(ln)
            cand = mm.group(1) if mm else ln
            if plausible_name(cand) and len(cand) < 50:
                near = clean_name(cand)
                break
        out["phones"].append({"phone": norm_phone(a, b, c), "kind": kind, "near_name": near,
                              "snippet": re.sub(r"\s+", " ", (before[-120:] + m.group(0) + after[:30])).strip(), **src})
    # ---- emails
    for m in EMAIL.finditer(t):
        e = m.group(0).strip(".").lower()
        dom = e.split("@")[-1]
        before = t[max(0, m.start() - 160):m.start()]
        kind = "PERSONAL" if dom in PERSONAL_DOMAINS else "PRO"
        near = ""
        mm = re.search(r"([A-Z][A-Za-z'.\-]+(?:\s+[A-Z][A-Za-z'.\-]+){1,4})\s*[,:\-–]?\s*$", before)
        if mm and plausible_name(mm.group(1)):
            near = clean_name(mm.group(1))
        out["emails"].append({"email": e, "kind": kind, "near_name": near,
                              "snippet": re.sub(r"\s+", " ", before[-100:] + e)[-160:], **src})
    # ---- people + addresses + relationships (block based)
    lines = [l.strip() for l in t.split("\n")]
    for i, ln in enumerate(lines):
        if not ln or len(ln) > 60:
            continue
        cand = re.sub(r"^\d+\.\s*", "", ln)
        cand = re.split(r"\s+(?:a/k/a|n/k/a|f/k/a)\b", cand, flags=re.I)[0]
        inline_rel = ""
        mr = re.match(r"(.+?),\s*(" + REL_WORDS + r")\s*$", cand, re.I)
        if mr:
            cand, inline_rel = mr.group(1), mr.group(2)
        if not plausible_name(cand):
            continue
        name = clean_name(cand)
        # gather following block (up to 6 lines) for address & relationship
        blk = lines[i + 1:i + 8]
        addr, rel = "", inline_rel
        street = ""
        for j, b in enumerate(blk):
            if plausible_name(re.split(r"\s+(?:a/k/a|n/k/a)", b)[0]) and j > 0 and not REL.search(b):
                break  # next person starts
            if not street and STREET.match(b) and not ZIPLINE.search(b):
                street = b
            z = ZIPLINE.search(b)
            if z and not addr:
                addr = (street + ", " if street and street not in b else "") + b
            r = REL.search(b)
            if r and not rel:
                rel = r.group(0)
        prev = " ".join(lines[max(0, i - 2):i])
        if not rel:
            r = re.search(REL_WORDS + r"\s*[,:]?\s*$", prev, re.I)
            if r:
                rel = r.group(0).strip(" ,:")
        ctx = " ".join(lines[max(0, i - 3):i + 4])
        is_pro = bool(re.search(r"\b(esq|attorney|florida bar|bar no|counsel|law)\b", ctx, re.I)) and not rel
        if (addr or rel) and not is_pro:
            out["people"].append({"name": name, "relationship": rel, "address": re.sub(r"\s+", " ", addr).strip(" ,"),
                                  **src})
    # inline "Petitioner, NAME, whose address is ..." / "residing at"
    for m in re.finditer(r"(?:Petitioner|Personal Representative|Petitioner's address)[,:]?\s+([A-Z][A-Za-z'.\- ]{4,50}?),?\s+(?:whose|who resides|residing)\s+(?:address is|at)\s+([^\n]{5,90}(?:\n[^\n]{3,60})?)", t):
        z = ZIPLINE.search(m.group(2))
        if plausible_name(m.group(1)):
            out["people"].append({"name": clean_name(m.group(1)), "relationship": "Petitioner",
                                  "address": re.sub(r"\s+", " ", m.group(2)[:z.end()] if z else m.group(2)).strip(" ,."), **src})
    return out
