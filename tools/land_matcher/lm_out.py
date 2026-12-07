"""LAND_MATCHES.xlsx + PARCELS.md writers."""
import datetime, os
import lm_core as C

MAIN_COLS = ["Rank", "Close-ready", "Close flags", "Confidence", "Why kept", "County", "Parcel ID", "Site address",
             "Acres", "Just value", "Land use", "Owner on roll", "Owner mailing address", "Decedent", "Case #",
             "Case type", "Date of death", "PR / petitioner", "Heirs / beneficiaries", "Attorney", "Attorney phone",
             "Other phones", "Emails", "Match reasons", "Other parcels (count / total value)", "Appraiser",
             "Tax bill (check delinquency)", "Tax deed cases", "Lead folder", "Status", "Notes"]
USER_COLS = ("Status", "Notes")


def classify(parcels, minv, package=True):
    """Return list of (parcel, why_kept) worth a main row."""
    good = [p for p in parcels if p["confidence"] in ("HIGH", "MEDIUM")]
    vac = [p for p in good if p["vacant"]]
    out = [(p, "VACANT >= $%s" % format(minv, ",")) for p in vac if (p.get("jv") or 0) >= minv]
    if package:
        small = [p for p in vac if (p.get("jv") or 0) < minv]
        tot = sum(p.get("jv") or 0 for p in vac)
        if len(vac) >= 2 and tot >= minv:
            out += [(p, "PACKAGE (all vacant = $%s)" % format(tot, ",")) for p in small]
    return out


def _addr(p):
    return " ".join(x for x in (p.get("mail1", ""), p.get("mcity", ""), p.get("mstate", ""), str(p.get("mzip", ""))) if x)


def rows_for(lead, parcels, minv, package):
    kept = classify(parcels, minv, package)
    good = [p for p in parcels if p["confidence"] in ("HIGH", "MEDIUM")]
    other = "%d / $%s" % (len(good), format(sum(p.get("jv") or 0 for p in good), ","))
    rows = []
    for p, why in kept:
        rows.append({
            "Close-ready": "YES" if lead["close_ready"] else "no", "Close flags": "; ".join(lead["close_flags"]),
            "Confidence": p["confidence"], "Why kept": why, "County": p["county"], "Parcel ID": p["parcel"],
            "Site address": " ".join(x for x in (p.get("site", ""), p.get("scity", "")) if x),
            "Acres": p.get("acres") or 0, "Just value": p.get("jv") or 0,
            "Land use": "%s %s" % (p.get("uc", ""), p.get("land_use", "")), "Owner on roll": p.get("owner_now") or p.get("owner_full", ""),
            "Owner mailing address": _addr(p), "Decedent": lead["subject"], "Case #": lead["case"],
            "Case type": lead["record_type"], "Date of death": lead["dod"], "PR / petitioner": lead["pr"],
            "Heirs / beneficiaries": lead["heirs"][:600], "Attorney": lead["attorney"], "Attorney phone": lead["attorney_phone"],
            "Other phones": lead["phones"], "Emails": lead["emails"], "Match reasons": "; ".join(p["why"]) + " [%s]" % p.get("src", ""),
            "Other parcels (count / total value)": other, "Appraiser": p["appraiser_url"],
            "Tax bill (check delinquency)": p["tax_url"], "Tax deed cases": p["taxdeed_url"], "Lead folder": lead["folder"],
            "_score": lead["close_score"], "_key": "%s|%s|%s" % (lead["case"], p["county"], p["parcel"])})
    return rows


def parcels_md(lead, parcels, minv, package):
    kept = classify(parcels, minv, package)
    kk = {id(p) for p, _ in kept}
    L = ["# Land matched to %s  (%s)" % (lead["subject"], lead["case"]), "",
         "_Built %s by READYLAND LAND MATCHER from the state tax roll + county parcel data. Verify ownership, "
         "liens and taxes before relying on it._" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "",
         "**Close-ready:** %s  |  %s" % ("YES" if lead["close_ready"] else "no", "; ".join(lead["close_flags"]) or "-"),
         "**PR:** %s  |  **Attorney:** %s %s" % (lead["pr"] or "-", lead["attorney"] or "-", lead["attorney_phone"]), ""]
    if kept:
        L += ["## Vacant land worth working", "", "| Confidence | County | Parcel | Site | Acres | Just value | Use | Owner on roll | Why kept |",
              "|---|---|---|---|---|---|---|---|---|"]
        for p, why in kept:
            L.append("| %s | %s | [%s](%s) | %s | %s | $%s | %s | %s | %s |" % (
                p["confidence"], p["county"], p["parcel"], p["appraiser_url"], p.get("site", ""), p.get("acres", ""),
                format(p.get("jv") or 0, ","), p.get("land_use", ""), p.get("owner_now") or p.get("owner_full", ""), why))
    else:
        L += ["No vacant parcel of $%s+ matched with HIGH/MEDIUM confidence." % format(minv, ",")]
    rest = [p for p in parcels if id(p) not in kk]
    if rest:
        L += ["", "## All other parcels under this name", "", "| Confidence | County | Parcel | Site | Use | Just value | Owner on roll | Match reasons |",
              "|---|---|---|---|---|---|---|---|"]
        for p in rest[:60]:
            L.append("| %s | %s | [%s](%s) | %s | %s | $%s | %s | %s |" % (
                p["confidence"], p["county"], p["parcel"], p["appraiser_url"], p.get("site", ""), p.get("land_use", ""),
                format(p.get("jv") or 0, ","), p.get("owner_now") or p.get("owner_full", ""), "; ".join(p["why"])))
    L += ["", "Tax status: open the tax bill link per parcel (county-taxes.net blocks automated checks). Tax deed: %s"
          % ("https://lee.realtdm.com" if lead["county"] == "Lee" else "https://lake.realtdm.com"), ""]
    return "\n".join(L)


def _read_user_cols(path):
    keep = {}
    try:
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True)
        ws = wb["LAND MATCHES"]
        hdr = None
        for r in ws.iter_rows(values_only=True):
            if hdr is None:
                hdr = list(r)
                continue
            d = dict(zip(hdr, r))
            k = "%s|%s|%s" % (d.get("Case #"), d.get("County"), d.get("Parcel ID"))
            u = {c: d.get(c) for c in USER_COLS if d.get(c)}
            if u:
                keep[k] = u
        wb.close()
    except Exception:
        pass
    return keep


def write_xlsx(path, main_rows, low_rows, all_rows, case_rows, minv):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    user = _read_user_cols(path) if os.path.exists(path) else {}
    main_rows.sort(key=lambda r: (r["Close-ready"] != "YES", -r["_score"], r["Confidence"] != "HIGH", -(r["Just value"] or 0)))
    wb = Workbook()
    ws = wb.active
    ws.title = "LAND MATCHES"

    def sheet(ws, cols, rows, link_cols=("Appraiser", "Tax bill (check delinquency)", "Tax deed cases", "Lead folder")):
        ws.append(cols)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F6F43")
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for i, r in enumerate(rows, 1):
            if "Rank" in cols:
                r["Rank"] = i
            ws.append([r.get(c, "") for c in cols])
            for j, c in enumerate(cols, 1):
                if c in link_cols and r.get(c):
                    cell = ws.cell(row=i + 1, column=j)
                    cell.hyperlink = r[c]
                    cell.value = "OPEN FOLDER" if c == "Lead folder" else "open"
                    cell.font = Font(color="0563C1", underline="single")
                if c == "Just value":
                    ws.cell(row=i + 1, column=j).number_format = '"$"#,##0'
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for j, c in enumerate(cols, 1):
            ws.column_dimensions[ws.cell(row=1, column=j).column_letter].width = min(max(10, len(c) + 2), 40)

    for r in main_rows:
        r.update(user.get(r["_key"], {}))
    sheet(ws, MAIN_COLS, main_rows)
    sheet(wb.create_sheet("POSSIBLE (low confidence)"), MAIN_COLS[1:-2], low_rows)
    sheet(wb.create_sheet("ALL PARCELS"), ["Case #", "Decedent", "Confidence", "County", "Parcel ID", "Site address",
                                           "Land use", "Just value", "Acres", "Owner on roll", "Match reasons", "Appraiser"], all_rows)
    sheet(wb.create_sheet("CASES"), ["Case #", "Decedent", "Close-ready", "Close flags", "Vacant $%s+ matches" % format(minv, ","),
                                     "Best vacant value", "Parcels matched (HIGH/MED)", "Names searched", "PR / petitioner",
                                     "Attorney", "Attorney phone", "Lead folder"], case_rows)
    ab = wb.create_sheet("ABOUT")
    for line in ["READYLAND LAND MATCHER - built %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                 "Sources: Florida DOR certified tax roll (NAL) for Lee + Lake; Lee County live parcel layer (LeePA data) for current owner/co-owners.",
                 "Confidence: HIGH = name + middle + address/parcel link; MEDIUM = full name + middle, few same-name owners; LOW = possible, check by hand.",
                 "Close-ready = Letters of Administration issued or Order of Summary Administration entered (and no discharge order).",
                 "Tax delinquency is NOT checked automatically (county-taxes.net blocks bots) - use the tax bill link.",
                 "Status and Notes columns are kept between runs."]:
        ab.append([line])
    tmp = path + ".tmp.xlsx"
    wb.save(tmp)
    try:
        os.replace(tmp, path)
        return path
    except PermissionError:
        alt = path.replace(".xlsx", "_%s.xlsx" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        os.replace(tmp, alt)
        return alt
