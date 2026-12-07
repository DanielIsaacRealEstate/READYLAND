"""Shared engine body: modes 'list' (parcel ids) and 'sweep' (vacant land)."""
import os
import re
import sqlite3
import sys
import time

from . import portal
from .browser import PortalSession


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def roll_lookup(county_code, parcels):
    """Enrich parcels from the county roll sqlite (owner, mailing, situs, uc, jv)."""
    cfg = portal.county_cfg(county_code)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    db = os.path.join(root, cfg["roll"])
    out = {}
    if not os.path.exists(db):
        return out
    con = sqlite3.connect(db)
    try:
        for p in parcels:
            row = con.execute(
                "SELECT parcel,owner,mail1,mail2,mcity,mstate,mzip,site,scity,szip,uc,jv,legal "
                "FROM p WHERE UPPER(REPLACE(parcel,' ',''))=UPPER(REPLACE(?,' ','')) LIMIT 1",
                (p,)).fetchone()
            if row:
                out[p] = dict(zip(
                    ["parcel", "owner", "mail1", "mail2", "mcity", "mstate", "mzip",
                     "site", "scity", "szip", "uc", "jv", "legal"], row))
    finally:
        con.close()
    return out


def sweep_candidates(county_code, max_parcels, min_value):
    """Vacant/ag land from the roll, biggest just-value first."""
    cfg = portal.county_cfg(county_code)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    db = os.path.join(root, cfg["roll"])
    if not os.path.exists(db):
        raise FileNotFoundError("county roll not found: %s" % db)
    marks = ",".join("?" * len(portal.VACANT_UC))
    con = sqlite3.connect(db)
    try:
        rows = con.execute(
            "SELECT parcel,owner,mail1,mail2,mcity,mstate,mzip,site,scity,szip,uc,jv,legal "
            "FROM p WHERE UPPER(COALESCE(uc,'')) IN (%s) AND COALESCE(jv,0) >= ? "
            "ORDER BY COALESCE(jv,0) DESC LIMIT ?" % marks,
            tuple(portal.VACANT_UC) + (min_value, max_parcels)).fetchall()
    finally:
        con.close()
    keys = ["parcel", "owner", "mail1", "mail2", "mcity", "mstate", "mzip",
            "site", "scity", "szip", "uc", "jv", "legal"]
    return [dict(zip(keys, r)) for r in rows]


def mailing(rec):
    parts = [rec.get("mail1"), rec.get("mail2")]
    city = " ".join(x for x in ([rec.get("mcity"), rec.get("mstate")] if rec.get("mcity")
                                else []) if x)
    line = _clean(" ".join(x for x in parts if x))
    tail = _clean(" ".join(x for x in [city, rec.get("mzip")] if x))
    return _clean(", ".join(x for x in [line, tail] if x))


def situs(rec, parsed):
    s = _clean(rec.get("site"))
    city = _clean(" ".join(x for x in [rec.get("scity"), rec.get("szip")] if x))
    if s:
        return _clean(", ".join(x for x in [s, city] if x))
    return parsed.get("situs") or ""


def _flags(years_unpaid, total_due, td, bills):
    f = []
    if len(years_unpaid) >= 2:
        f.append("2+_YEARS_UNPAID")
    if len(years_unpaid) >= 3:
        f.append("3+_YEARS_UNPAID")
    if td.get("found"):
        f.append("TAX_DEED_APPLICATION_FILED")
    if td.get("sale_date"):
        f.append("TAX_DEED_SALE_DATE_SET")
    # long-time payer who stopped: 3+ paid years, then unpaid
    paid_years = [b["year"] for b in bills if b["status"].lower().startswith("paid")]
    if years_unpaid and len(paid_years) >= 3:
        f.append("LONG_PAYER_STOPPED")
    if total_due and total_due >= 10000:
        f.append("OWES_10K_PLUS")
    return f


def pull_parcel(job, cfg_code, sess, rec, label):
    """Pull one parcel. Returns (row or None, stats)."""
    parcel = _clean(rec.get("parcel"))
    stats = {"parcels": 0, "pdfs": 0, "unpaid": 0, "misses": 0}
    hit = portal.find_account(cfg_code, parcel)
    if not hit:
        stats["misses"] += 1
        job.log("  not in the county account index: %s" % parcel)
        return None, stats
    uuid = portal.account_uuid(hit)
    if not uuid:
        stats["misses"] += 1
        job.log("  account has no parcel link: %s" % parcel)
        return None, stats

    portal_id = _clean(hit.get("external_id")) or parcel
    url = portal.account_url(cfg_code, uuid)
    html = sess.page(url)
    parsed = portal.parse_account(html)
    unpaid = portal.unpaid_bills(parsed)
    years_unpaid = sorted({b["year"] for b in unpaid})
    total_due = parsed.get("amount_due") or parsed.get("total_due") or 0.0
    if not total_due and unpaid:
        total_due = round(sum(b["due"] or 0 for b in unpaid), 2)
    stats["unpaid"] = 1 if (unpaid or (total_due or 0) > 0) else 0

    td = portal.taxdeed_lookup(cfg_code, parcel, getattr(sess, "_http", None))
    if not td.get("checked"):
        td["note"] = "tax-deed site did not answer"
    td["flag"] = ("TAX_DEED_NOT_CHECKED" if not td.get("checked") else
                  ("TAX_DEED_APPLICATION_FILED" if td.get("found") else "NO_TAX_DEED_CASE"))

    owner = _clean(parsed.get("owner")) or _clean(rec.get("owner")) or "UNKNOWN OWNER"
    folder = job.lead_folder(owner, portal_id)
    docs = 0
    n = 0
    for b in unpaid:
        if not b.get("bill_id"):
            continue
        n += 1
        dest = job.doc_path(folder, portal_id, n, "%s TAX BILL" % b["year"])
        try:
            sess.download("%s/bills/%s/print" % (url, b["bill_id"]), dest)
            docs += 1
        except Exception as e:
            job.log("  PDF failed %s %s: %s" % (parcel, b["year"], str(e)[:80]))
    stats["pdfs"] += docs

    flags = _flags(years_unpaid, total_due, td, parsed["bills"])
    if td.get("flag") == "TAX_DEED_NOT_CHECKED":
        flags.append("TAX_DEED_NOT_CHECKED")
    if not unpaid and not (total_due or 0) > 0:
        flags.append("PAID_IN_FULL")
    status = "DELINQUENT" if (unpaid or (total_due or 0) > 0) else "PAID IN FULL"

    extra = {
        "roll_parcel": parcel,
        "years_unpaid": years_unpaid,
        "total_due": total_due,
        "land_use": _clean(rec.get("uc")),
        "just_value": rec.get("jv"),
        "legal": _clean(rec.get("legal")),
        "bills": parsed["bills"],
        "tax_deed": td,
        "account_url": portal.public_account_url(cfg_code, uuid),
    }
    row = {
        "record_number": portal_id,
        "record_type": "Real Estate - tax account",
        "filed_date": "",
        "subject_name": owner,
        "petitioner_name": owner,
        "petitioner_address": mailing(rec),
        "property": situs(rec, parsed),
        "amount": ("$%.2f" % total_due) if total_due else "",
        "flags": "; ".join(flags),
        "status": status,
        "folder_path": folder,
        "docs": str(docs),
        "url": extra["account_url"],
        "extra": portal.json_dumps(extra),
    }
    return row, stats


def main(job, county_code):
    cfg = portal.county_cfg(county_code)
    mode = job.d.get("mode") or "list"
    inputs = job.inputs or {}
    limit = int(job.d.get("limit") or 0)

    if mode == "sweep":
        max_parcels = int(limit or inputs.get("max_parcels") or 50)
        min_value = int(inputs.get("min_value") or 0)
        job.log("%s sweep: vacant/ag land, just value >= %d, up to %d parcels"
                % (cfg["name"], min_value, max_parcels))
        recs = sweep_candidates(county_code, max_parcels, min_value)
    else:
        ids = inputs.get("parcel_ids") or []
        f = inputs.get("parcel_ids_file")
        if f and os.path.exists(f):
            with open(f, encoding="utf-8-sig", errors="replace") as fh:
                ids = fh.read()
        if isinstance(ids, str):
            ids = [x for x in re.split(r"[,\s;]+", ids) if x]
        ids = [_clean(x) for x in ids if _clean(x)]
        if not ids:
            job.log("No parcel numbers given.")
            return job.finish(8, "No parcel numbers supplied - paste parcel IDs separated by commas.")
        if limit:
            ids = ids[:limit]
        job.log("%s parcel list: %d parcel(s)" % (cfg["name"], len(ids)))
        recs = [roll_lookup(county_code, ids).get(p) or {"parcel": p} for p in ids]

    total = len(recs)
    if not total:
        return job.finish(0, "No parcels matched that search - nothing to pull.")

    sess = PortalSession(job.profile(), job.log, show=bool(job.d.get("show_browser")))
    leads = pdfs = paid = 0
    try:
        sess.warm()
        job.log("Cloudflare solved, session ready.")
    except Exception as e:
        job.log("Could not get through Cloudflare: %s" % str(e)[:120])
        sess.close()
        return job.finish(2, "The county site kept refusing the automated browser. "
                             "Run again with 'show browser' on, or wait a few minutes.")

    try:
        for i, rec in enumerate(recs, 1):
            parcel = rec.get("parcel")
            job.progress(i, total, parcel)
            if job.already_pulled(parcel):
                job.log("  %s pulled in an earlier run - skipped" % parcel)
                continue
            try:
                row, st = pull_parcel(job, county_code, sess, rec, parcel)
                pdfs += st["pdfs"]
                if row and mode == "sweep" and row["status"] == "PAID IN FULL":
                    paid += 1
                    job.log("  %s paid in full - not a lead" % parcel)
                    job.mark_pulled(parcel, row["folder_path"], complete=True)
                    continue
                if row:
                    job.emit_lead(row)
                    job.mark_pulled(parcel, row["folder_path"], complete=True)
                    leads += 1
                    job.log("  %s %s | %s | %s | %s doc(s)"
                            % (parcel, row["subject_name"][:28], row["amount"] or "$0",
                               row["flags"] or row["status"], row["docs"]))
            except Exception as e:
                job.record_error(parcel, "pull", e)
            portal.polite_sleep(1.0, 1.5)
    finally:
        sess.close()

    missing = leads - len([1 for _ in range(0)])  # placeholder kept simple
    summary = ("%s: %d lead(s), %d PDF(s) from %d parcel(s)%s"
               % (cfg["name"], leads, pdfs, total,
                  ("; %d paid in full" % paid) if paid else ""))
    job.log(summary)
    code = 0 if job.errors.n == 0 else 4
    return job.finish(code, summary)
