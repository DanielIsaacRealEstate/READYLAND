"""Live Lee County parcel layer (Lee County GIS, LeePA data, ArcGIS Online). Read-only
queries through the READYLAND Scrapling fetch layer. Confirms current owner/value of
matched Lee parcels and finds parcels where the decedent is a co-owner (O_OTHERS)."""
import json, sys, time, urllib.parse
import lm_core as C

LEE = "https://services2.arcgis.com/LvWGAAhHwbCJ2GMP/arcgis/rest/services/Lee_County_Parcels/FeatureServer/0/query"
FIELDS = ("STRAP,FOLIOID,DORCODE,JUST,LAND,GISACRES,SITEADDR,SITECITY,SITEZIP,O_NAME,O_OTHERS,O_ADDR1,O_CITY,O_STATE,"
          "O_ZIP,S_1DATE,S_1AMOUNT,LEGAL,Property_URL")


class LeeLive:
    def __init__(self, log):
        self.log, self.fx, self.ok, self.calls, self.fail = log, None, True, 0, 0
        try:
            if C.ROOT not in sys.path:
                sys.path.insert(0, C.ROOT)
            from core.fetch import Fetch
            self.fx = Fetch(engine_id="land_matcher", log=lambda m: log(m, show=False), timeout=40, tries=3, min_gap=0.4)
        except Exception as e:
            log("  live lookup: core fetch layer unavailable (%s) - using Scrapling directly" % type(e).__name__, show=False)

    def _get(self, where, n=200):
        if not self.ok:
            return []
        url = LEE + "?" + urllib.parse.urlencode({"where": where, "outFields": FIELDS, "returnGeometry": "false",
                                                  "f": "json", "resultRecordCount": n})
        self.calls += 1
        try:
            if self.fx is not None:
                p = self.fx.get(url, allow_escalate=False)
                txt = (p.body or b"").decode("utf-8", "ignore") if isinstance(p.body, (bytes, bytearray)) else ""
                if not txt.lstrip().startswith("{"):
                    txt = p.html or txt
                    if not txt.lstrip().startswith("{") and "{" in txt:   # JSON wrapped in <html><body><p>
                        import html as _h
                        txt = _h.unescape(txt[txt.index("{"):txt.rindex("}") + 1])
            else:
                from scrapling.fetchers import Fetcher
                txt = Fetcher.get(url, timeout=40).body.decode("utf-8", "ignore")
            d = json.loads(txt)
            if "error" in d:
                raise RuntimeError(str(d["error"])[:120])
            return [f["attributes"] for f in d.get("features", [])]
        except Exception as e:
            self.fail += 1
            self.log("  live Lee lookup failed (%s) - using the tax roll only" % str(e)[:80], show=self.fail <= 2)
            if self.fail >= 5:
                self.ok = False
                self.log("  live Lee lookups switched off for this run (5 failures)")
            return []

    def by_name(self, last, first):
        k = ("%s %s" % (" ".join(last), first)).replace("'", "''")
        return self._get("O_NAME LIKE '%s%%' OR O_OTHERS LIKE '%%%s%%'" % (k, k))

    def by_strap(self, straps):
        out = []
        straps = [s for s in straps if s]
        for i in range(0, len(straps), 80):
            out += self._get("STRAP IN (%s)" % ",".join("'%s'" % s.replace("'", "") for s in straps[i:i + 80]), n=1000)
        return out

    def close(self):
        try:
            self.fx and self.fx.close()
        except Exception:
            pass


def to_parcel(a):
    others = (a.get("O_OTHERS") or "").strip()
    owner = (a.get("O_NAME") or "").strip()
    return {"parcel": a.get("STRAP") or "", "owner": owner,
            "owner_full": (owner.rstrip(" &+") + (" & " + others if others else "")).strip(),
            "mail1": a.get("O_ADDR1") or "", "mcity": a.get("O_CITY") or "", "mstate": a.get("O_STATE") or "",
            "mzip": a.get("O_ZIP") or "", "site": a.get("SITEADDR") or "", "scity": a.get("SITECITY") or "",
            "szip": a.get("SITEZIP") or "", "uc": C.dor3(a.get("DORCODE")), "jv": C.money(a.get("JUST")),
            "lv": C.money(a.get("LAND")), "acres": round(float(a.get("GISACRES") or 0), 3), "legal": a.get("LEGAL") or "",
            "url": a.get("Property_URL") or "", "folio": a.get("FOLIOID"),
            "last_sale": time.strftime("%m/%d/%Y", time.gmtime((a.get("S_1DATE") or 0) / 1000)) if a.get("S_1DATE") else "",
            "last_sale_amt": C.money(a.get("S_1AMOUNT")), "src": "live"}
