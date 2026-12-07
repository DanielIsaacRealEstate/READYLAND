#!/usr/bin/env python3
import json, csv, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.utils import get_column_letter

A={json.loads(l)["fips"]:json.loads(l) for l in open("out/passA.jsonl")}
B={}
if os.path.exists("out/passB.jsonl"):
    B={json.loads(l)["fips"]:json.loads(l) for l in open("out/passB.jsonl")}

rows=[]
for fips,a in A.items():
    b=B.get(fips)
    if b and b.get("sold_90d") is not None:
        s90=b["sold_90d"]; ctype=b.get("quality","precise")
        rec={"sold_90d":s90,"sold_30d":b.get("sold_30d"),"momentum_30_90":b.get("momentum_30_90"),
             "median_lot_acres":b.get("median_lot_acres"),"min_lot_acres":b.get("min_lot_acres"),
             "max_lot_acres":b.get("max_lot_acres"),"median_sold_price":b.get("median_sold_price"),
             "min_sold_price":b.get("min_sold_price"),"max_sold_price":b.get("max_sold_price"),
             "median_price_per_acre":b.get("median_price_per_acre"),"pct_lots_under_1ac":b.get("pct_lots_under_1ac"),
             "pct_lots_over_10ac":b.get("pct_lots_over_10ac"),"sample_n":b.get("sample_n"),"regionId":b.get("regionId")}
    else:
        s90=a.get("bbox_90d"); ctype="estimate(upper-bound)"
        rec={"sold_90d":s90,"sold_30d":None,"momentum_30_90":None,"median_lot_acres":None,"min_lot_acres":None,
             "max_lot_acres":None,"median_sold_price":None,"min_sold_price":None,"max_sold_price":None,
             "median_price_per_acre":None,"pct_lots_under_1ac":None,"pct_lots_over_10ac":None,"sample_n":None,"regionId":None}
    rec.update({"state":a["st"],"county":a["name"],"fips":fips,"lat":a["lat"],"lng":a["lng"],"count_type":ctype})
    rec["_sort"]=s90 if s90 is not None else -1
    rows.append(rec)

rows.sort(key=lambda r:-r["_sort"])
for i,r in enumerate(rows,1): r["rank"]=i

COLS=[("rank","Rank"),("state","State"),("county","County"),("sold_90d","Sold 90d"),("sold_30d","Sold 30d"),
      ("momentum_30_90","Momentum 30/90"),("median_lot_acres","Med Lot (ac)"),("min_lot_acres","Min Lot"),
      ("max_lot_acres","Max Lot"),("median_sold_price","Med Sold $"),("min_sold_price","Min $"),
      ("max_sold_price","Max $"),("median_price_per_acre","Med $/acre"),("pct_lots_under_1ac","% <1ac"),
      ("pct_lots_over_10ac","% >10ac"),("sample_n","Sample N"),("count_type","Count Type"),
      ("fips","FIPS"),("regionId","ZillowRegionId"),("lat","Lat"),("lng","Lng")]

# CSV
with open("out/land_activity_ranked.csv","w",newline="",encoding="utf-8") as f:
    w=csv.writer(f); w.writerow([h for _,h in COLS])
    for r in rows: w.writerow([r.get(k) for k,_ in COLS])

# ---- colorful xlsx ----
wb=Workbook()
HEAD=PatternFill("solid",fgColor="1F3864"); HEADF=Font(bold=True,color="FFFFFF",size=11)
BAND=PatternFill("solid",fgColor="EAF1FB")
GREEN=PatternFill("solid",fgColor="C6EFCE"); YEL=PatternFill("solid",fgColor="FFEB9C")
thin=Side(style="thin",color="D9D9D9"); border=Border(thin,thin,thin,thin)
CEN=Alignment(horizontal="center",vertical="center")

def style_sheet(ws, data, title):
    ws.append([h for _,h in COLS])
    for c in ws[1]:
        c.fill=HEAD; c.font=HEADF; c.alignment=CEN; c.border=border
    for r in data:
        ws.append([r.get(k) for k,_ in COLS])
    n=ws.max_row
    for ri in range(2,n+1):
        s90=ws.cell(ri,4).value
        for ci in range(1,len(COLS)+1):
            cell=ws.cell(ri,ci); cell.border=border
            if ri%2==0: cell.fill=BAND
        # tier highlight on Sold 90d cell
        if isinstance(s90,(int,float)):
            if s90>=70: ws.cell(ri,4).fill=GREEN
            elif s90>=40: ws.cell(ri,4).fill=YEL
        # $ formats
        for ci in (10,11,12,13):
            v=ws.cell(ri,ci).value
            if isinstance(v,(int,float)): ws.cell(ri,ci).number_format='$#,##0'
        for ci in (7,8,9,6):
            v=ws.cell(ri,ci).value
            if isinstance(v,(int,float)): ws.cell(ri,ci).number_format='0.00'
    # color scale on Sold 90d
    ws.conditional_formatting.add(f"D2:D{n}",
        ColorScaleRule(start_type="min",start_color="FFFFFF",mid_type="percentile",mid_value=70,mid_color="9BC2E6",end_type="max",end_color="2E75B6"))
    widths=[6,7,26,10,10,15,12,9,9,13,12,12,12,8,8,9,20,9,15,10,10]
    for i,wd in enumerate(widths,1): ws.column_dimensions[get_column_letter(i)].width=wd
    ws.freeze_panes="A2"
    ws.auto_filter.ref=f"A1:{get_column_letter(len(COLS))}{n}"

ws1=wb.active; ws1.title="All Counties Ranked"
style_sheet(ws1, rows, "all")

precise=[r for r in rows if r["count_type"]=="precise"]
ws2=wb.create_sheet("Top Markets (precise)")
style_sheet(ws2, precise, "precise")

# state summary
ws3=wb.create_sheet("State Summary")
st_tot={}
for r in precise:
    d=st_tot.setdefault(r["state"],{"sold90":0,"counties":0,"q70":0})
    d["sold90"]+=r["sold_90d"] or 0; d["counties"]+=1
    if (r["sold_90d"] or 0)>=70: d["q70"]+=1
ws3.append(["State","Precise counties","Total 90d land sales","Counties >=70/90d"])
for c in ws3[1]: c.fill=HEAD; c.font=HEADF; c.alignment=CEN; c.border=border
for st,d in sorted(st_tot.items(),key=lambda x:-x[1]["sold90"]):
    ws3.append([st,d["counties"],d["sold90"],d["q70"]])
for ri in range(2,ws3.max_row+1):
    for ci in range(1,5):
        ws3.cell(ri,ci).border=border
        if ri%2==0: ws3.cell(ri,ci).fill=BAND
for i,wd in enumerate([8,18,22,20],1): ws3.column_dimensions[get_column_letter(i)].width=wd
ws3.freeze_panes="A2"

wb.save("out/land_activity_ranked.xlsx")
print("BUILT:",len(rows),"counties |",len(precise),"precise |","q70=",sum(1 for r in precise if (r['sold_90d'] or 0)>=70))
print("files: out/land_activity_ranked.csv  out/land_activity_ranked.xlsx")
