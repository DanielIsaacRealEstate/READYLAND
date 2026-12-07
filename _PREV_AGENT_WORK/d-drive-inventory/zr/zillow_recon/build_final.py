#!/usr/bin/env python3
"""Single colorful, well-organized sheet: ZILLOW RESEARCH LAND ACTIVITY."""
import json, csv, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.utils import get_column_letter

A={json.loads(l)["fips"]:json.loads(l) for l in open("out/passA.jsonl")}
B={json.loads(l)["fips"]:json.loads(l) for l in open("out/passB.jsonl")}
import os
CT=json.load(open("out/ct_extra.json")) if os.path.exists("out/ct_extra.json") else {}
for k,v in CT.items(): B[k]=v
ST=json.load(open("out/straggler.json")) if os.path.exists("out/straggler.json") else {}
for k,v in ST.items(): B[k]=v  # Carson City/StMarys/30d fixes

rows=[]
# append CT-8 legacy counties (fips not present in gazetteer A)
for k,v in CT.items():
    if k not in A:
        r=dict(sold_90d=v.get("sold_90d") or 0,sold_30d=v.get("sold_30d"),momentum=v.get("momentum_30_90"),
               med_lot=v.get("median_lot_acres"),min_lot=v.get("min_lot_acres"),max_lot=v.get("max_lot_acres"),
               med_price=v.get("median_sold_price"),min_price=v.get("min_sold_price"),max_price=v.get("max_sold_price"),
               ppa=v.get("median_price_per_acre"),u1=v.get("pct_lots_under_1ac"),o10=v.get("pct_lots_over_10ac"),
               sample=v.get("sample_n"),region=v.get("regionId"),quality="precise",
               state=v["st"],county=v["name"],fips=k,lat=v["lat"],lng=v["lng"])
        r["_s"]=r["sold_90d"] if r["sold_90d"] is not None else -1
        rows.append(r)
for fips,a in A.items():
    if "Planning Region" in a["name"]: continue  # drop inflated CT planning-region rows
    b=B.get(fips)
    if b and b.get("sold_90d") is not None:
        s90=b["sold_90d"]; q=b.get("quality","precise")
        rec=dict(sold_90d=s90,sold_30d=b.get("sold_30d"),momentum=b.get("momentum_30_90"),
                 med_lot=b.get("median_lot_acres"),min_lot=b.get("min_lot_acres"),max_lot=b.get("max_lot_acres"),
                 med_price=b.get("median_sold_price"),min_price=b.get("min_sold_price"),max_price=b.get("max_sold_price"),
                 ppa=b.get("median_price_per_acre"),u1=b.get("pct_lots_under_1ac"),o10=b.get("pct_lots_over_10ac"),
                 sample=b.get("sample_n"),region=b.get("regionId"),quality=q)
    else:
        s90=a.get("bbox_90d") or 0; q="estimate"
        rec=dict(sold_90d=s90,sold_30d=None,momentum=None,med_lot=None,min_lot=None,max_lot=None,
                 med_price=None,min_price=None,max_price=None,ppa=None,u1=None,o10=None,sample=None,region=None,quality=q)
    rec.update(state=a["st"],county=a["name"],fips=fips,lat=a["lat"],lng=a["lng"])
    rec["_s"]=s90 if s90 is not None else -1
    rows.append(rec)
rows.sort(key=lambda r:-r["_s"])
for i,r in enumerate(rows,1): r["rank"]=i

COLS=[("rank","Rank"),("state","State"),("county","County"),("sold_90d","Sold 90d"),("sold_30d","Sold 30d"),
      ("momentum","Momentum 30/90"),("med_lot","Med Lot (ac)"),("med_price","Med Sold $"),("ppa","Med $/Acre"),
      ("u1","% <1ac"),("o10","% >10ac"),("min_price","Min $"),("max_price","Max $"),("min_lot","Min Lot"),
      ("max_lot","Max Lot"),("sample","Sample"),("quality","Data"),("fips","FIPS"),("region","Zillow RegionID"),
      ("lat","Lat"),("lng","Lng")]
NC=len(COLS)

# CSV
with open("out/ZILLOW_RESEARCH_LAND_ACTIVITY.csv","w",newline="",encoding="utf-8") as f:
    w=csv.writer(f); w.writerow([h for _,h in COLS])
    for r in rows: w.writerow([r.get(k) for k,_ in COLS])

# XLSX single colorful sheet
wb=Workbook(); ws=wb.active; ws.title="ZILLOW RESEARCH LAND ACTIVITY"
NAVY=PatternFill("solid",fgColor="15315B"); STEEL=PatternFill("solid",fgColor="1F4E79")
BAND=PatternFill("solid",fgColor="EAF1FB"); GREEN=PatternFill("solid",fgColor="C6EFCE")
YEL=PatternFill("solid",fgColor="FFEB9C"); GREY=PatternFill("solid",fgColor="F2F2F2")
thin=Side(style="thin",color="D9D9D9"); border=Border(thin,thin,thin,thin)
CEN=Alignment(horizontal="center",vertical="center"); LEF=Alignment(horizontal="left",vertical="center")

# Row1 title banner
ws.merge_cells(start_row=1,start_column=1,end_row=1,end_column=NC)
t=ws.cell(1,1,"ZILLOW RESEARCH  —  LAND ACTIVITY")
t.font=Font(bold=True,color="FFFFFF",size=16); t.fill=NAVY; t.alignment=Alignment(horizontal="center",vertical="center")
ws.row_dimensions[1].height=28
# Row2 subtitle/legend
ws.merge_cells(start_row=2,start_column=1,end_row=2,end_column=NC)
s=ws.cell(2,1,"Vacant land sold · $100k+ · last 90 & 30 days · disclosure states only (excl. FL/TX) · ranked by 90-day volume    |    GREEN = 70+/90d (liquid)  ·  YELLOW = 40-69  ·  Data: precise = polygon-verified, estimate = bbox upper-bound")
s.font=Font(italic=True,color="FFFFFF",size=9); s.fill=STEEL; s.alignment=Alignment(horizontal="center",vertical="center")
ws.row_dimensions[2].height=22
# Row3 headers
HR=3
for j,(k,h) in enumerate(COLS,1):
    c=ws.cell(HR,j,h); c.fill=NAVY; c.font=Font(bold=True,color="FFFFFF",size=10); c.alignment=CEN; c.border=border
# data
for r in rows:
    ws.append([r.get(k) for k,_ in COLS])
n=ws.max_row
for ri in range(HR+1,n+1):
    for ci in range(1,NC+1):
        cell=ws.cell(ri,ci); cell.border=border
        if ri%2==0: cell.fill=BAND
        cell.alignment=LEF if ci==3 else CEN
    s90=ws.cell(ri,4).value
    if isinstance(s90,(int,float)):
        if s90>=70: ws.cell(ri,4).fill=GREEN
        elif s90>=40: ws.cell(ri,4).fill=YEL
    for ci in (8,9,12,13):   # $ cols
        v=ws.cell(ri,ci).value
        if isinstance(v,(int,float)): ws.cell(ri,ci).number_format='$#,##0'
    for ci in (6,7,14,15):   # ratio/acre cols
        v=ws.cell(ri,ci).value
        if isinstance(v,(int,float)): ws.cell(ri,ci).number_format='0.00'
    for ci in (10,11):       # pct
        v=ws.cell(ri,ci).value
        if isinstance(v,(int,float)): ws.cell(ri,ci).number_format='0"%"'
    # grey out estimate 'Data' cell
    if ws.cell(ri,17).value=="estimate": ws.cell(ri,17).fill=GREY
ws.conditional_formatting.add("D%d:D%d"%(HR+1,n),
    ColorScaleRule(start_type="min",start_color="FFFFFF",mid_type="percentile",mid_value=60,mid_color="9BC2E6",end_type="max",end_color="2E75B6"))
W=[6,7,26,10,10,15,13,13,12,8,8,12,12,9,9,8,10,8,15,10,10]
for i,wd in enumerate(W,1): ws.column_dimensions[get_column_letter(i)].width=wd
ws.freeze_panes="D%d"%(HR+1)
ws.auto_filter.ref="A%d:%s%d"%(HR,get_column_letter(NC),n)
wb.save("out/ZILLOW_RESEARCH_LAND_ACTIVITY.xlsx")
prec=sum(1 for r in rows if r["quality"]=="precise")
print("BUILT single sheet: %d counties | precise=%d | est=%d | q70=%d"%(len(rows),prec,len(rows)-prec,sum(1 for r in rows if r["sold_90d"]>=70)))
