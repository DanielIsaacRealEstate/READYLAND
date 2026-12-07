import csv
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
R=[r for r in csv.DictReader(open("out/MOTIVATED_LAND_CLEAN.csv",encoding="utf-8")) if r["Tier"] in ("SCORCHING","HOT")]
cols=["Tier","Motiv Score","Motivation (Source Signals)","County","State","Property Address","City","Zip","Owner","Owner Type","Owner Parcels (this list)","Owner Mailing","Est Value","Est Equity","Equity %","Yrs Owned","Lot Acres","Last Sold","Foreclosure Auction","Lat","Lng","Propwire ID"]
wb=Workbook(); ws=wb.active; ws.title="MOTIVATED LAND"
ws.append(cols)
hf=PatternFill("solid",fgColor="0F3D2E"); hfont=Font(bold=True,color="FFFFFF",size=10)
for ci in range(1,len(cols)+1):
    c=ws.cell(1,ci); c.fill=hf; c.font=hfont; c.alignment=Alignment(vertical="center",wrap_text=True,horizontal="center")
tc={"SCORCHING":"C0392B","HOT":"E67E22","WARM":"2E86C1"}
vi=cols.index("Est Value")+1; ei=cols.index("Est Equity")+1
for r in R: ws.append([r.get(c) for c in cols])
for row in range(2,len(R)+2):
    t=ws.cell(row,1).value
    cc=ws.cell(row,1); cc.fill=PatternFill("solid",fgColor=tc.get(t,"999999")); cc.font=Font(bold=True,color="FFFFFF",size=9); cc.alignment=Alignment(horizontal="center")
    for idx in (vi,ei):
        m=ws.cell(row,idx)
        try: m.value=float(m.value); m.number_format="\"\$\"#,##0"
        except: pass
ws.freeze_panes="A2"
W={"Tier":11,"Motiv Score":6,"Motivation (Source Signals)":36,"County":15,"State":6,"Property Address":26,"City":16,"Zip":7,"Owner":30,"Owner Type":12,"Owner Parcels (this list)":9,"Owner Mailing":34,"Est Value":12,"Est Equity":12,"Equity %":8,"Yrs Owned":7,"Lot Acres":8,"Last Sold":11,"Foreclosure Auction":15,"Lat":10,"Lng":11,"Propwire ID":12}
for ci,name in enumerate(cols,1): ws.column_dimensions[get_column_letter(ci)].width=W.get(name,12)
ws.auto_filter.ref=f"A1:{get_column_letter(len(cols))}{len(R)+1}"
wb.save("out/MOTIVATED_LAND_COLORFUL.xlsx"); print("wrote COLORFUL xlsx rows=",len(R))
