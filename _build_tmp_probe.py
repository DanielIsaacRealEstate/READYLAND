import sys
sys.stdout.reconfigure(encoding='utf-8')
import openpyxl
p = r'C:\Users\Owner\Desktop\READYLAND\LEADS\LEE\ZILLOW_LAND\LISTINGS_20261206_2034\ZILLOW_LAND_LEE.xlsx'
wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
ws = wb['Listings']
for i, r in enumerate(ws.iter_rows(values_only=True)):
    if i > 2: break
    print(i, [str(v)[:26] if v is not None else '' for v in r])
print()
p2 = r'C:\Users\Owner\Desktop\READYLAND\LEADS\LAND_MATCHES.xlsx'
wb2 = openpyxl.load_workbook(p2, read_only=True, data_only=True)
for sh in ['LAND MATCHES','POSSIBLE (low confidence)']:
    ws2 = wb2[sh]
    print('SHEET', sh)
    for i, r in enumerate(ws2.iter_rows(values_only=True)):
        if i > 1: break
        print('  ', i, [str(v)[:22] if v is not None else '' for v in r])