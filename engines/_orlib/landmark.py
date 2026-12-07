"""LandmarkWeb (Pioneer Technology Group) - Lee, Hernando, Martin, Citrus, St Johns, Escambia,
Indian River, Okeechobee...

session  : GET / ; POST Search/SetDisclaimer ; GET search/index?section=...
search   : POST Search/<NameSearch|DocumentTypeSearch|InstrumentNumberSearch|BookPageSearch|
                       CaseNumberSearch|LegalSearch|ParcelIdSearch>   (returns the results grid html)
rows     : POST Search/GetSearchResults (DataTables JSON)
document : POST Document/Index (session doc) ; POST Document/GetDocumentInformation (names, pages)
           GET  Document/GetDocumentImage/?documentId=..&index=0&pageNum=N&type=normal  (page images)
Lee sits behind Akamai -> transport=browser (real Chrome, requests run inside the page).
"""
import html as _html, re, time

H = {"X-Requested-With": "XMLHttpRequest"}


def _clean(v):
    s = str(v or "")
    s = s.replace("_PLUS_", "<br>")
    for p in ("unclickable_", "hidden_", "nobreak_", "legalfield_"):
        s = s.replace(p, "")
    s = re.sub(r"<div[^>]*showSearchExtraItems[^>]*>.*?</div>", "", s, flags=re.S)
    parts = [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", x))).strip() for x in re.split(r"<br\s*/?>", s, flags=re.I)]
    return [p for p in parts if p]


def _info(h):
    """label -> list of values from GetDocumentInformation html."""
    out = {}
    for m in re.finditer(r'<label for="([^"]+)"[^>]*>.*?</label>\s*</td>\s*<td[^>]*>(.*?)</td>', h, re.S):
        out[m.group(1).strip().lower()] = _clean(m.group(2))
    return out


class Landmark:
    platform = "landmark"
    cap = 2000

    def __init__(self, t, cfg, log):
        self.t, self.cfg, self.log = t, cfg, log
        self.base = cfg["base"].rstrip("/")            # https://host/LandmarkWeb
        self.path = re.sub(r"^https?://[^/]+", "", self.base)
        self._types = None
        self.search_html = ""
        self._doc_session = None

    # ---------------------------------------------------------------- session
    async def open(self):
        sec = "searchCriteriaDocuments"
        if self.t.kind == "browser":
            await self.t.goto(self.base + "/", wait=5, wall_wait=150)
            await self.t.human(10)
            await self.t.tab.sleep(4)
            await self.t.eval("typeof LaunchDisclaimer==='function' && LaunchDisclaimer('%s')" % sec)
            await self.t.tab.sleep(2)
            try:
                await self.t.eval("typeof SetDisclaimer==='function' && SetDisclaimer()")
            except Exception:
                pass
            await self.t.tab.sleep(6)
            h = await self.t.wait_wall(180)
            if "docTypeArray" not in h:
                h = await self.t.goto(self.base + "/search/index?theme=.blue&section=%s&quickSearchSelection=" % sec, wait=5, wall_wait=180)
            self.search_html = h
        else:
            await self.t.request("GET", self.base + "/")
            await self.t.request("POST", self.base + "/Search/SetDisclaimer", headers=H)
            r = await self.t.request("GET", self.base + "/search/index?theme=.blue&section=%s&quickSearchSelection=" % sec)
            self.search_html = r.text
        if "docTypeArray" not in self.search_html:
            if "Session Has Expired" in self.search_html:
                raise RuntimeError("the portal session expired before the search page opened")
            from core.safety import SiteChanged
            raise SiteChanged("the LandmarkWeb search page (document type list)", self.base)
        m = re.findall(r"<option value='(\d+)'>Show first", self.search_html)
        if m:
            self.cap = max(int(x) for x in m)

    async def doc_types(self):
        if self._types is None:
            self._types = [(a, b, c) for a, b, c in re.findall(
                r"docTypeArray\[\d+\]\s*=\s*\{id:'(\d+)',\s*code:'([^']*)',\s*description:'([^']*)'\}", self.search_html)]
        return self._types

    # ----------------------------------------------------------------- search
    def _base_crit(self):
        return {"exclude": "false", "ReturnIndexGroups": "false", "recordCount": str(self.cap),
                "townName": "", "mobileHomesOnly": "false"}

    async def search(self, kind, p):
        c = self._base_crit()
        df, dt = p.get("date_from") or "", p.get("date_to") or ""
        if kind == "types":
            c.update(doctype=",".join(p["type_ids"]), beginDate=df, endDate=dt); url = "DocumentTypeSearch"
        elif kind == "name":
            c.update(searchLikeType="0", type="0", name=p["name"], doctype=",".join(p.get("type_ids") or []),
                     bookType="0", beginDate=df, endDate=dt, selectedNamesIds="", includeNickNames="false", selectedNames="")
            url = "NameSearch"
        elif kind == "instrument":
            c.update(searchLikeType="2", instrumentNumber=p["number"], bookType="0"); url = "InstrumentNumberSearch"
        elif kind == "bookpage":
            c.update(bookType=self.cfg.get("or_book_type", "2"), book=p["book"], page=p["page"]); url = "BookPageSearch"
        elif kind == "case":
            c.update(searchLikeType="0", caseNumber=p["number"], doctype="", beginDate=df, endDate=dt); url = "CaseNumberSearch"
        elif kind == "legal":
            c.update(searchLikeType="1", legal=p["text"], doctype="", beginDate=df, endDate=dt); url = "LegalSearch"
        elif kind == "parcel":
            c.update(searchLikeType="0", parcelId=p["text"], doctype="", beginDate=df, endDate=dt); url = "ParcelIdSearch"
        else:
            raise ValueError(kind)
        r = await self.t.request("POST", self.base + "/Search/" + url, data=c, headers=H)
        grid = r.text
        if "Invalid Captcha" in grid or ("g-recaptcha" in grid and "resultsTable" not in grid):
            from core.safety import Blocked
            raise Blocked("the portal asked for a captcha on this search")
        if "Session Has Expired" in grid:
            raise RuntimeError("portal session expired")
        cols = re.findall(r'<th[^>]*column="([^"]*)"[^>]*class="headerrow[^"]*"', grid)
        if not cols:   # other attribute order
            cols = [m.group(1) for m in re.finditer(r'<th[^>]*class="headerrow[^"]*"[^>]*?(?:column="([^"]*)")?[^>]*>', grid)]
        cols = [c_ or "" for c_ in cols]
        dt_ = {"draw": "1", "start": "0", "length": "-1", "search[value]": "", "search[regex]": "false"}
        for i in range(max(len(cols), 30) + 5):
            dt_["columns[%d][data]" % i] = str(i)
            dt_["columns[%d][searchable]" % i] = "true"
            dt_["columns[%d][orderable]" % i] = "false"
        r = await self.t.request("POST", self.base + "/Search/GetSearchResults", data=dt_, headers=H)
        try:
            d = r.json()
        except Exception:
            raise RuntimeError("results came back unreadable (%s)" % r.text[:80])
        rows = d.get("data") or []
        total = int(d.get("recordsTotal") or len(rows))
        return [self._rec(x, cols) for x in rows], total

    def _rec(self, x, cols):
        def col(name):
            if name in cols:
                v = x.get(str(cols.index(name)))
                return _clean(v)
            return []
        did = (col("docid") or [""])[0] if "docid" in cols else ""
        if not did:
            vals = [str(v) for k, v in x.items() if k.isdigit() and str(v).startswith("hidden_") and re.fullmatch(r"hidden_\d{4,}", str(v))]
            did = vals[-1].replace("hidden_", "") if vals else re.sub(r"\D.*", "", str(x.get("DT_RowId", "")).replace("doc_", ""))
        return {
            "doc_id": did, "instrument": " ".join(col("instrumentnumber")),
            "book": " ".join(col("book")), "page": " ".join(col("page")), "book_type": " ".join(col("booktype")),
            "doc_type": " ".join(col("documenttype")), "record_date": (col("recorddate") or [""])[0][:10],
            "direct": col("directname"), "reverse": col("reversename"),
            "legal": " ".join(col("legal")), "parcel": " ".join(col("parcelid")), "case": " ".join(col("casenumber")),
            "consideration": " ".join(col("consideration")), "pages": None, "url": self.base + "/",
        }

    # -------------------------------------------------------------- documents
    async def detail(self, rec):
        await self.t.request("POST", self.base + "/Document/Index", data={"id": rec["doc_id"], "row": "1", "navigationType": ""}, headers=H)
        await self.t.request("POST", self.base + "/Document/SetSessionDocumentId", data={"documentId": rec["doc_id"]}, headers=H)
        r = await self.t.request("POST", self.base + "/Document/GetDocumentInformation", data={"id": rec["doc_id"]}, headers=H)
        info = _info(r.text)
        try:
            rec["pages"] = int(re.sub(r"\D", "", (info.get("number of pages") or ["0"])[0]) or 0)
        except Exception:
            rec["pages"] = 0
        for k_, dst in (("grantor", "direct"), ("grantee", "reverse")):
            if info.get(k_) and not rec.get(dst):
                rec[dst] = info[k_]
        if info.get("parcel") and not rec.get("parcel"):
            rec["parcel"] = "; ".join(info["parcel"])
        if info.get("doc legal") and not rec.get("legal"):
            rec["legal"] = "; ".join(info["doc legal"])
        if info.get("comments"):
            rec["comments"] = "; ".join(info["comments"])
        return rec

    async def documents(self, rec):
        from .transport import sniff
        await self.detail(rec)
        n = rec.get("pages") or 1
        pages = []
        for i in range(1, min(n, 400) + 1):
            url = "%s/Document/GetDocumentImage/?documentId=%s&index=0&pageNum=%d&type=normal&time=%s&rotate=0" % (
                self.base, rec["doc_id"], i, time.strftime("%m/%d/%Y %H:%M:%S"))
            r = await self.t.request("GET", url)
            k = sniff(r.body)
            if k not in ("png", "jpg", "tif", "gif", "pdf"):
                raise RuntimeError("page %d came back as %s, not an image" % (i, k))
            pages.append((r.body, k))
        return [(rec["doc_type"], pages, "pages")]
