"""Lake County FL delinquent-tax advertisement -> CSV.

The Tax Collector publishes ONE annual print PDF (no CSV/XLS/API):
  https://laketax.com/legal-advertisements/   ->  <year>RealEstate.pdf
It is a 3+-column newspaper layout, so columns must be cropped apart before parsing.

    python parse_legal_pdf.py <delinquent.pdf> <out.csv>

Each item is:  seq  account(NNNNNNNNNN-NNN-NNNNN)  [XX]  amount
followed by an owner/legal line.
"""
import csv, re, sys
import pdfplumber

ITEM = re.compile(r"^\s*(\d{1,6})\s+(\d{10}-\d{3}-\d{5})\s+(?:([A-Z]{2})\s+)?([\d,]+\.\d{2})\s*$")


def gutters(page):
    xs = sorted({round(l["x0"], 1) for l in page.lines if abs(l["x0"] - l["x1"]) < 1.5})
    w = page.width
    cuts = [0.0] + [x for x in xs if 0.15 * w < x < 0.9 * w] + [w]
    return cuts


def parse(path):
    rows = []
    with pdfplumber.open(path) as pdf:
        cuts = gutters(pdf.pages[0])
        for page in pdf.pages:
            for a, b in zip(cuts, cuts[1:]):
                if b - a < 40:
                    continue
                txt = page.crop((a, 0, b, page.height)).extract_text() or ""
                lines = [l.rstrip() for l in txt.split("\n")]
                for i, line in enumerate(lines):
                    m = ITEM.match(line)
                    if not m:
                        continue
                    nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
                    owner, legal = nxt, ""
                    sp = re.search(r"\s{2,}", nxt)
                    if sp:
                        owner, legal = nxt[:sp.start()].strip(), nxt[sp.end():].strip()
                    rows.append({"seq": int(m.group(1)), "account": m.group(2),
                                 "code": m.group(3) or "", "amount": m.group(4).replace(",", ""),
                                 "owner": owner, "legal": legal})
    return rows


if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    rows = parse(src)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["seq", "account", "code", "amount", "owner", "legal"])
        w.writeheader()
        w.writerows(rows)
    print("%d items, %d unique accounts -> %s" % (len(rows), len({r['account'] for r in rows}), out))
