"""One lead -> matched parcels with a confidence score and the reasons."""
import re
import lm_core as C
import lm_names as N


def conf_label(s):
    return "HIGH" if s >= 85 else "MEDIUM" if s >= 65 else "LOW" if s >= 50 else ""


def _norm_pid(p):
    return re.sub(r"[^A-Z0-9]", "", (p or "").upper())


def _roll_to_parcel(r, county):
    d = dict(r)
    d["county"] = county
    d["owner_full"] = r.get("owner", "")
    d["acres"] = round((r.get("sqft") or 0) / 43560.0, 3)
    d["src"] = "roll"
    return d


def links(county, p):
    pid = p.get("parcel", "")
    if county == "Lee":
        ap = p.get("url") or ("https://www.leepa.org/Display/DisplayParcel.aspx?FolioID=%s" % p["folio"] if p.get("folio")
                              else "https://www.leepa.org/Search/PropertySearch.aspx")
        return ap, "https://lee.county-taxes.net/public/search/property_tax?search_query=%s" % pid, \
            "https://lee.realtdm.com/public/cases/list"
    ak = p.get("altkey") or ""
    ap = ("https://www.lakecopropappr.com/property-details.aspx?AltKey=%s" % ak) if ak else "https://www.lakecopropappr.com/"
    return ap, "https://lake.county-taxes.net/public/search/property_tax?search_query=%s" % (ak or pid), \
        "https://lake.realtdm.com/public/cases/list"


def match_lead(lead, rolls, live, log):
    from lm_live import to_parcel
    variants = []
    for nm in lead["names"]:
        for v in N.variants(nm, natural=True):
            key = (v["first"], tuple(v["middles"]), tuple(v["last"]), v["suffix"])
            if key not in [(x["first"], tuple(x["middles"]), tuple(x["last"]), x["suffix"]) for x in variants]:
                variants.append(v)
    found = {}

    def consider(county, p, m):
        k = (county, _norm_pid(p["parcel"]))
        if k not in found or m["score"] > found[k]["m"]["score"]:
            p["m"] = m
            found[k] = p

    for county, roll in rolls.items():
        for v in variants:
            try:
                cands = roll.candidates(v["last"][-1], v["firsts"])
            except Exception as e:
                log.error(lead["case"], "roll lookup %s" % county, e)
                continue
            for r in cands:
                m = N.match_owner(r.get("owner", ""), v)
                if m:
                    consider(county, _roll_to_parcel(r, county), m)
    for pid in lead.get("pids_in_docs") or []:
        for county, roll in rolls.items():
            r = roll.by_parcel(_norm_pid(pid) if county == "Lee" else pid)
            if r:
                p = _roll_to_parcel(r, county)
                k = (county, _norm_pid(p["parcel"]))
                m = dict((found.get(k) or {}).get("m") or {"score": 50, "why": [], "position": "", "flags": [],
                                                           "variant": "parcel id in filings"})
                m["score"] += 40
                m["why"] = list(m["why"]) + ["parcel ID written in the court filings"]
                p["m"] = m
                found[k] = p
    if live is not None and "Lee" in rolls and live.ok:
        seen = set()
        for v in variants:
            k = (tuple(v["last"]), v["first"])
            if k in seen:
                continue
            seen.add(k)
            for a in live.by_name(v["last"], v["first"]):
                p = to_parcel(a)
                p["county"] = "Lee"
                m = N.match_owner(p["owner_full"], v)
                if not m:
                    continue
                kk = ("Lee", _norm_pid(p["parcel"]))
                old = found.get(kk)
                if old:
                    for f in ("owner", "owner_full", "jv", "lv", "uc", "url", "folio", "acres", "last_sale",
                              "last_sale_amt", "mail1", "mcity", "mstate", "mzip"):
                        if p.get(f) not in (None, "", 0):
                            old[f] = p[f]
                    old["src"] = "roll+live"
                    if m["score"] > old["m"]["score"]:
                        old["m"] = m
                else:
                    p["m"] = m
                    found[kk] = p
        need = [p["parcel"] for (c, _), p in found.items() if c == "Lee" and p.get("src") == "roll"]
        if need:
            for a in live.by_strap(need):
                p = to_parcel(a)
                old = found.get(("Lee", _norm_pid(p["parcel"])))
                if not old:
                    continue
                if p["owner_full"] and not any(N.match_owner(p["owner_full"], v) for v in variants):
                    old["owner_changed"] = p["owner_full"]
                for f in ("jv", "lv", "uc", "url", "folio", "acres", "last_sale", "last_sale_amt"):
                    if p.get(f) not in (None, "", 0):
                        old[f] = p[f]
                old["owner_now"] = p["owner_full"]
                old["src"] = "roll+live"
    dec_keys = {C.addr_key(a) for a in lead.get("dec_addrs") or []} - {""}
    party_keys = {C.addr_key(a) for a in lead.get("party_addrs") or []} - {""}
    linked = set()
    for p in found.values():
        m = p["m"]
        mk, sk = C.addr_key(p.get("mail1", "")), C.addr_key(p.get("site", ""))
        p["mail_key"] = mk
        bonus, why = 0, []
        if mk and mk in dec_keys:
            bonus, why = 30, ["owner mailing address = decedent's address in the filings"]
        elif sk and sk in dec_keys:
            bonus, why = 30, ["parcel site = decedent's address in the filings"]
        elif mk and mk in party_keys:
            bonus, why = 20, ["tax bill mailed to a PR/heir address from the filings"]
        if any("parcel ID written" in w for w in m["why"]):
            bonus = max(bonus, 1)
        p["score"] = m["score"] + bonus
        p["why"] = list(m["why"]) + why
        if bonus and mk:
            linked.add(mk)
    for p in found.values():
        if p["mail_key"] in linked and not any("address" in w for w in p["why"]):
            p["score"] += 25
            p["why"].append("same mailing address as a parcel already tied to the decedent")
    unlinked = {p["mail_key"] or p["parcel"] for p in found.values() if p["mail_key"] not in linked}
    people = len(unlinked) + (1 if linked else 0)
    if people > 1:
        pen = 8 * min(people - 1, 4)
        for p in found.values():
            if p["mail_key"] not in linked:
                p["score"] -= pen
                p["why"].append("%d different owners share this name (-%d)" % (people, pen))
    out = []
    for p in found.values():
        if p.get("owner_changed"):
            p["score"] = min(p["score"] - 30, 55)
            p["why"].append("SOLD/NOT THE ESTATE: live record now shows owner %s" % p["owner_changed"])
        p["confidence"] = conf_label(p["score"])
        if not p["confidence"]:
            continue
        p["variant"] = p["m"].get("variant", "")
        p["position"] = p["m"].get("position", "")
        p["owner_flags"] = p["m"].get("flags", [])
        p["vacant"] = p.get("uc", "") in C.VACANT
        p["land_use"] = C.dor_desc(p.get("uc"))
        p["appraiser_url"], p["tax_url"], p["taxdeed_url"] = links(p["county"], p)
        p.pop("m", None)
        out.append(p)
    out.sort(key=lambda x: (-x["score"], -(x.get("jv") or 0)))
    return out
