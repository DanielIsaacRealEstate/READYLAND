"""Text + OCR layer with a disk cache. Returns a list of page texts per PDF."""
import hashlib, io, json, os, re

STAMP = re.compile(r"(eFiled\s+Lee\s*County\s*Clerk\s*of\s*Courts\s*Page\s*\d+|Filing\s*#\s*\d+\s*E-Filed[^\n]*|E-Filed\s+\d\d/\d\d/\d{4}[^\n]*)", re.I)
_win = None
_rapid = None


def _cache_dir():
    d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "READYLAND", "ocr_cache")
    os.makedirs(d, exist_ok=True)
    return d


def _key(path):
    st = os.stat(path)
    return hashlib.sha1(f"{os.path.abspath(path).lower()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()


def _ocr_png(png):
    """Windows built-in OCR first (fast, good), RapidOCR fallback."""
    global _win, _rapid
    if _win is not False:
        try:
            import winocr
            from PIL import Image
            _win = True
            res = winocr.recognize_pil_sync(Image.open(io.BytesIO(png)), "en-US")
            lines = res.get("lines") if isinstance(res, dict) else None
            if lines:
                return "\n".join(l.get("text", "") for l in lines)
            return res.get("text", "") if isinstance(res, dict) else str(res)
        except Exception:
            _win = False
    if _rapid is not False:
        try:
            if _rapid is None:
                from rapidocr_onnxruntime import RapidOCR
                _rapid = RapidOCR()
            r, _ = _rapid(png)
            return "\n".join(x[1] for x in (r or []))
        except Exception:
            _rapid = False
    return ""


def meaningful(t):
    return len(re.sub(r"[^A-Za-z0-9]", "", STAMP.sub("", t or "")))


def pdf_pages(path, ocr=True, max_ocr_pages=40, dpi=200):
    """-> list of (page_no, text, how) where how in text|ocr|empty."""
    ck = os.path.join(_cache_dir(), _key(path) + ".json")
    if os.path.exists(ck):
        try:
            data = json.load(open(ck, encoding="utf-8"))
            if data.get("ocr_done") or not ocr:
                return [tuple(x) for x in data["pages"]]
        except Exception:
            pass
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    out = []
    try:
        doc = fitz.open(path)
    except Exception:
        return []
    ocred = 0
    for i, pg in enumerate(doc):
        t = pg.get_text() or ""
        how = "text"
        if meaningful(t) < 80:
            if ocr and ocred < max_ocr_pages:
                try:
                    png = pg.get_pixmap(dpi=dpi).tobytes("png")
                    o = _ocr_png(png)
                    ocred += 1
                    if meaningful(o) > meaningful(t):
                        t, how = o, "ocr"
                except Exception:
                    pass
            if meaningful(t) < 10:
                how = "empty"
        out.append((i + 1, t, how))
    try:
        json.dump({"path": path, "ocr_done": bool(ocr), "pages": out}, open(ck, "w", encoding="utf-8"))
    except Exception:
        pass
    return out
