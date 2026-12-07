"""Acclaim (Harris Recording / AcclaimWeb) - Brevard, Broward, Santa Rosa, Pinellas...

search pages : POST /AcclaimWeb/search/SearchType<Kind>?Length=6  (sets the session search)
results      : POST /AcclaimWeb/Search/GridResults  (Telerik JSON, paged)
document     : GET  /AcclaimWeb/Image/DocumentPdfAllPages/<TransactionItemId>  (whole doc as one PDF)
"""
import re, time
from datetime import datetime, timezone

H = {"X-Requested-With": "XMLHttpRequest"}


def _date(v):
    m = re.search(r"/Date\((-?\d+)", str(v or ""))
    if m:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).strftime("%m/%d/%Y")
    return str(v or "")[:10]


def _names(v):
    return [n.strip() for n in re.split(r"\r?\n|<br\s*/?>|\|", str(v or "")) if n.strip()]


class Acclaim:
    platform = "acclaim"
    page_size = 500
    cap = 2000          # most Acclaim sites stop at ~2000 rows per search -> runner splits dates

    def __init__(self, t, cfg, log):
        self.t, self.cfg, self.log = t, cfg, log
        self.base = cfg["base"].rstrip("/")          # https://host/AcclaimWeb
        self._types = None

    async def open(self):
        # Some installs sit under /AcclaimWeb, some (Lake) at the host root, so build the
        # return path from our own base instead of assuming /AcclaimWeb.
        path = self.base.split("://", 1)[-1]
        path = path[path.find("/"):] if "/" in path else ""
        r = await self.t.request("GET", self.base + "/search/SearchTypeDocType")
        if "name=\"disclaimer\"" in r.text or "/search/Disclaimer" in r.url:
            await self.t.request("POST", self.base + "/search/Disclaimer?st=" + (path or "") + "/search/SearchTypeDocType",
                                 data={"disclaimer": "true"})
            r = await self.t.request("GET", self.base + "/search/SearchTypeDocType")
        self._doctype_html = r.text
        if "DocTypeInfoCheckBox" not in r.text:
            from core.safety import SiteChanged
            raise SiteChanged("the document-type list", self.base)

    async def doc_types(self):
        if self._types is None:
            out = []
            for m in re.finditer(r'<input[^>]*name="DocTypeInfoCheckBox"[^>]*value="([^"]*)"[^>]*/?>\s*(?:<[^>]+>\s*)*([^<]*)', self._doctype_html):
                desc = m.group(2).strip()
                code = (re.search(r"\(([^()]*)\)\s*$", desc) or [None, ""])[1]
                out.append((m.group(1), code, re.sub(r"\s*\([^()]*\)\s*$", "", desc)))
            self._types = out
        return self._types

    async def _grid(self):
        rows, page = [], 1
        while True:
            r = await self.t.request("POST", self.base + "/Search/GridResults", headers=H,
                                     data={"page": str(page), "size": str(self.page_size), "orderBy": "~", "groupBy": "~", "filter": "~"})
            d = r.json()
            data = d.get("data") or []
            rows += data
            total = int(d.get("total") or 0)
            if not data or len(rows) >= total or page > 40:
                break
            page += 1
        return [self._rec(x) for x in rows], len(rows)

    def _desc_for(self, code):
        """Some installs (Lake) send only the doc-type CODE ('LP'), so look up the description
        from the portal's own type list to keep the readable label and the group matching."""
        code = (code or "").strip().upper()
        if not code or not self._types:
            return ""
        for tid, c, desc in self._types:
            if (c or "").strip().upper() == code:
                return desc
        return ""

    def _rec(self, x):
        tid = str(x.get("TransactionItemId") or "")
        bp = str(x.get("BookPage") or "")
        book, page = (bp.split("/") + [""])[:2] if "/" in bp else ("", "")
        return {
            "doc_id": tid, "instrument": str(x.get("InstrumentNumber") or "").strip(),
            "book": book.strip(), "page": page.strip(), "book_type": x.get("BookType") or "",
            "doc_type": ((x.get("DocTypeDescription") or "").strip()
                         or self._desc_for(x.get("DocType")) or (x.get("DocType") or "").strip()),
            "doc_code": (x.get("DocType") or "").strip(),
            "record_date": _date(x.get("RecordDate")),
            "direct": _names(x.get("DirectName")), "reverse": _names(x.get("IndirectName")),
            "legal": (x.get("DocLegalDescription") or "").strip(),
            "parcel": (str(x.get("ParcelNumber") or "")).strip(),
            "case": (x.get("CaseNumber") or "") or "", "consideration": str(x.get("Consideration") or ""),
            "pages": None, "url": self.base + "/Details/Index/" + tid,
        }

    def _dt(self, type_ids):
        return ",".join(type_ids or [])

    async def search(self, kind, p):
        """kind: types | name | instrument | bookpage | case | legal"""
        b = self.base
        df, dt = p.get("date_from") or "1/1/1950", p.get("date_to") or time.strftime("%m/%d/%Y")
        if kind == "types":
            await self.t.request("POST", b + "/search/SearchTypeDocType?Length=6", headers=H, data={
                "DocTypes": self._dt(p["type_ids"]), "RecordDateFrom": df, "RecordDateTo": dt,
                "DateRangeList": " ", "X-Requested-With": "XMLHttpRequest"})
        elif kind == "name":
            await self.t.request("POST", b + "/search/SearchTypeName?Length=6", headers=H, data={
                "SearchOnName": p["name"], "PartyType": "Both", "DocTypes": self._dt(p.get("type_ids")),
                "RecordDateFrom": df, "RecordDateTo": dt, "DateRangeList": " ", "X-Requested-With": "XMLHttpRequest"})
        elif kind == "instrument":
            await self.t.request("POST", b + "/search/SearchTypeInstrumentNumber?Length=6", headers=H, data={
                "InstrumentNumber": p["number"], "BookTypesDisplay": "OR",
                "BookTypeInfoCheckBox": str(self.cfg.get("or_book_type", "3")), "X-Requested-With": "XMLHttpRequest"})
        elif kind == "bookpage":
            await self.t.request("POST", b + "/search/SearchTypeBookPage?Length=6", headers=H, data={
                "BookNumber": p["book"], "PageNumber": p["page"], "BookTypeInfoCheckBox": str(self.cfg.get("or_book_type", "3")), "X-Requested-With": "XMLHttpRequest"})
        elif kind == "case":
            await self.t.request("POST", b + "/search/SearchTypeCaseNumber?Length=6", headers=H, data={
                "CaseNumber": p["number"], "CaseNumberFilter": "0", "DocTypes": self._dt(p.get("type_ids")),
                "RecordDateFrom": df, "RecordDateTo": dt, "DateRangeList": " ", "X-Requested-With": "XMLHttpRequest"})
        elif kind == "legal":
            await self.t.request("POST", b + "/search/SearchTypeDocLegal?Length=6", headers=H, data={
                "Subdivision": p.get("subdivision", ""), "Lot": p.get("lot", ""), "Block": p.get("block", ""),
                "SubdivisionFilter": "1", "RecordDateFrom": df, "RecordDateTo": dt, "DateRangeList": " ",
                "X-Requested-With": "XMLHttpRequest"})
        else:
            raise ValueError(kind)
        return await self._grid()

    async def documents(self, rec):
        r = await self.t.request("GET", self.base + "/Image/DocumentPdfAllPages/" + rec["doc_id"])
        from .transport import sniff, DocNotReleased
        k = sniff(r.body)
        if k != "pdf":
            low = r.text[:400].lower()
            if "has not been released" in low:
                raise DocNotReleased("the clerk has not released this image for public viewing")
            raise RuntimeError("portal returned %s instead of the PDF" % k)
        return [(rec["doc_type"], r.body, "pdf")]
