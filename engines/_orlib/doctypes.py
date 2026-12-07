"""User-facing document groups -> regexes matched against each portal's own doc-type list."""
import re

# label shown in the menu : (include regex, exclude regex, party regex or None)
GROUPS = {
    "Lis Pendens (pre-foreclosure)":        (r"LIS\s*PEND|^LP\d*$|NOTICE OF (?:ACTION|SUIT)|FORECLOSURE", r"RELEASE|SATISF|CANCEL|DISCHARGE|WITHDRAW", None),
    "Liens (all kinds)":                    (r"\bLIEN|^LN\w*$|^L$|CLAIM OF LIEN|^CL$", r"SATISF|RELEASE|WITHDRAW|DISCHARGE|CONTEST|TRANSFER|BOND|PARTIAL", None),
    "Medicaid / AHCA estate liens":         (r"\bLIEN|CLAIM|MEDICAID|NOTICE|^LN\w*$|^L$", r"SATISF|RELEASE|WITHDRAW", r"AGENCY FOR HEALTH|AHCA|HEALTH CARE ADMIN|MEDICAID|DEPT OF CHILDREN|DEPARTMENT OF CHILDREN"),
    "Code enforcement liens / orders":      (r"CODE|LIEN|ORDER|^LN\w*$|^O$|^ORD$|NUISANCE|VIOLATION", r"SATISF|RELEASE|WITHDRAW|MORTGAGE", r"CODE ENF|SPECIAL MAGISTRATE|HEARING OFFICER|COUNTY|CITY OF|TOWN OF|VILLAGE OF|BOARD OF|MUNICIPAL"),
    "Judgments":                            (r"JUDG|^J$|^JUD\w*$|^CCJ$|ABSTRACT OF JUDG", r"SATISF|RELEASE|BOND|INJUNCTION|DISMISS|MARRIAGE|DOM", None),
    "Federal / state tax liens":            (r"TAX LIEN|FEDERAL TAX|STATE TAX|IRS|^FTL$|^STL$|WARRANT", r"RELEASE|WITHDRAW|SATISF", None),
    "Deeds (warranty, quitclaim, PR, etc.)": (r"\bDEED|^D\d*$|^DB$|^WD$|^QCD$|^QC$|^PRD$", r"TAX DEED|AGREEMENT|CONTRACT|MORTGAGE|TRUST|RELEASE|EXEMPT DOC|COMBO", None),
    "Tax deeds":                            (r"TAX DEED|^TD$|^TXD$", r"", None),
    "Tax certificates / tax sale":          (r"TAX CERT|TAX SALE|CERTIFICATE OF TAX|APPLICATION FOR TAX DEED", r"", None),
    "Mortgages":                            (r"MORTGAGE|^MTG\w*$|^M$|DEED OF TRUST", r"SATISF|RELEASE|ASSIGN|MODIF|CHATTEL|PARTIAL|COMBO", None),
    "Satisfactions / releases":             (r"SATISF|RELEASE|^SAT\w*$|^REL\w*$|^PR$|DISCHARGE", r"EASEMENT", None),
    "Death certificates":                   (r"DEATH", r"", None),
    "Affidavits (heirship, continuous marriage...)": (r"AFFIDAVIT|^AFF\w*$|^AF$|HEIR|CONTINUOUS MARRIAGE|DOMICILE", r"", None),
    "Probate (orders, letters, wills, summary admin)": (r"PROBATE|LETTERS|^LTR$|ORDER ADMIT|ADMINISTRATION|PERSONAL REP|\bWILL\b|^PRO\w*$|^OAW$|^OAPR$|^PBO$|HOMESTEAD|DETERMINATION OF HOMESTEAD|DISCHARGE", r"MARRIAGE", None),
    "Court orders (all)":                   (r"\bORDER\b|^O$|^ORD$", r"ADMINISTRATIVE ORDER|ORDINANCE", None),
    "Notices of commencement (building)":   (r"COMMENCEMENT|^NOC$|^NC$", r"TERMINATION", None),
    "Easements / agreements (access, landlocked)": (r"EASEMENT|RIGHT OF WAY|ACCESS|AGREEMENT", r"RELEASE|MARRIAGE", None),
    "ALL document types":                   (r".", r"", None),
}
CHOICES = list(GROUPS)
DEFAULT = ["Lis Pendens (pre-foreclosure)"]


def compile_groups(labels):
    out = []
    for lab in labels or []:
        g = GROUPS.get(lab)
        if not g:
            continue
        inc, exc, party = g
        out.append((lab, re.compile(inc, re.I), re.compile(exc, re.I) if exc else None,
                    re.compile(party, re.I) if party else None))
    return out


def match_types(portal_types, labels):
    """portal_types: list of (id, code, description). Returns ids matching any chosen group."""
    groups = compile_groups(labels)
    ids = []
    for tid, code, desc in portal_types:
        for lab, inc, exc, party in groups:
            hay = [desc or "", code or ""]
            if any(inc.search(h) for h in hay if h) and not (exc and any(exc.search(h) for h in hay if h)):
                ids.append(str(tid))
                break
    return ids


def row_group(doc_type, parties, labels):
    """Which chosen group a result row belongs to (None = drop). Applies party filters."""
    groups = compile_groups(labels)
    p = " | ".join(parties or [])
    for lab, inc, exc, party in groups:
        if inc.search(doc_type or "") and not (exc and exc.search(doc_type or "")):
            if party and not party.search(p):
                continue
            return lab
    return None


def needs_party_filter(labels):
    return any(GROUPS.get(l, (0, 0, None))[2] for l in labels or [])


ENTITY = re.compile(r"\b(LLC|L L C|INC|CORP|CORPORATION|COMPANY|CO\b|BANK|N\.?A\.?$|MORTGAGE|LENDING|LOAN|FINANCIAL|CREDIT|"
                    r"SAVINGS|FUND|TRUST CO|SOCIETY|ASSOCIATION|ASSN|ASSOC|HOA|CONDOMINIUM|COUNTY|CITY OF|TOWN OF|"
                    r"VILLAGE OF|STATE OF|DEPARTMENT|DEPT|AGENCY|AUTHORITY|DISTRICT|UNITED STATES|SECRETARY|BOARD|"
                    r"SERVICES|SERVICING|CAPITAL|HOLDINGS|PARTNERS|LP$|L P$|LTD|ENTERPRISES|INVESTMENTS|PROPERTIES|"
                    r"REALTY|GROUP|MANAGEMENT|SYSTEMS|ELECTRONIC REGISTRATION|MERS|CLERK|COURT|TAX COLLECTOR|"
                    r"FEDERAL|NATIONAL|AMERICA|CHURCH|MINISTRIES|UNIVERSITY|HOSPITAL|HEALTH)\b", re.I)


def is_entity(name):
    return bool(ENTITY.search(name or ""))


# Doc types where the person we want is usually on the REVERSE (grantee/defendant) side
REVERSE_FIRST = re.compile(r"LIS PEND|LIEN|JUDG|^LP|^LN|^J|CLAIM|MEDICAID|CODE|ORDER|WARRANT|NOTICE|TAX", re.I)


def choose_subject(doc_type, direct, reverse, searched=None):
    """Pick the owner / debtor / decedent the lead is about."""
    direct = [n for n in (direct or []) if n and n.strip()]
    reverse = [n for n in (reverse or []) if n and n.strip()]
    if searched:
        key = re.sub(r"[^A-Z]", "", searched.upper())[:6]
        for n in direct + reverse:
            if key and re.sub(r"[^A-Z]", "", n.upper()).startswith(key):
                return n
    order = (reverse + direct) if REVERSE_FIRST.search(doc_type or "") else (direct + reverse)
    for n in order:
        if not is_entity(n):
            return n
    return order[0] if order else "UNKNOWN"


def flags_for(doc_type, parties):
    d = (doc_type or "").upper()
    p = " ".join(parties or []).upper()
    f = []
    if re.search(r"LIS PEND|^LP|FORECLOS", d):
        f.append("PRE_FORECLOSURE")
    if re.search(r"AGENCY FOR HEALTH|AHCA|MEDICAID", p + " " + d):
        f.append("MEDICAID_LIEN")
    if re.search(r"CODE ENF|SPECIAL MAGISTRATE", p) or "CODE" in d:
        f.append("CODE_LIEN")
    if "TAX DEED" in d or d in ("TD", "TXD"):
        f.append("TAX_DEED")
    if re.search(r"DEATH|HEIR|PROBATE|LETTERS|ADMINISTRATION|PERSONAL REP|CONTINUOUS MARRIAGE|ESTATE OF|DECEASED", d + " " + p):
        f.append("PROBATE_SIGNAL")
    if re.search(r"JUDG", d):
        f.append("JUDGMENT")
    if re.search(r"EASEMENT|ACCESS", d):
        f.append("ACCESS_EASEMENT")
    return f
