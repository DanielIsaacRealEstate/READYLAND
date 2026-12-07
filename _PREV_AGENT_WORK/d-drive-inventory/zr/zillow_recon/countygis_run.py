#!/usr/bin/env python3
import csv, sys
from collections import Counter
import countygis_pull as H

C=[
 {"county":"Maricopa","state":"AZ","page":1000,
  "url":"https://gis.mcassessor.maricopa.gov/arcgis/rest/services/Parcels/MapServer/0",
  "where":"PUC LIKE '00%'",
  "map":{"owner":"OWNER_NAME","owner_mailing":"MAIL_ADDRESS","mail_city":"MAIL_CITY","mail_state":"MAIL_STATE",
         "mail_zip":"MAIL_ZIP","address":"PHYSICAL_ADDRESS","city":"PHYSICAL_CITY","zip":"PHYSICAL_ZIP",
         "apn":"APN_DASH","acreage":"LAND_SIZE","land_use":"PUC","lat":"LATITUDE","lng":"LONGITUDE"}},
 {"county":"Pima","state":"AZ","page":2000,
  "url":"https://mapdata.tucsonaz.gov/public/rest/services/PublicMaps/PropertyHousing/MapServer/17",
  "where":"USE_DESC LIKE '%VACANT%'",
  "map":{"owner":"ADDRESSEE","owner_mailing":"ADDRESS","mail_city":"CITY","mail_state":"STATE_PROVINCE",
         "mail_zip":"POSTAL_CODE","address":"SITE_ADDRESS","zip":"SITE_ZIP","apn":"PARCEL","acreage":"GISACRES",
         "land_use":"USE_DESC","lat":"LAT","lng":"LON"}},
 {"county":"Pinal","state":"AZ","page":1000,
  "url":"https://rogue.casagrandeaz.gov/arcgis/rest/services/Pinal_County/Pinal_County_Parcels/MapServer/0",
  "where":"USEDSCRP LIKE '%VACANT%'",
  "map":{"owner":"OWNERNME1","owner_mailing":"PSTLADDRESS","mail_city":"PSTLCITY","mail_state":"PSTLSTATE",
         "mail_zip":"PSTLZIP5","address":"SITEADDRESS","apn":"PARCELID","acreage":"GROSSAC","land_use":"USEDSCRP"}},
 {"county":"Davidson","state":"TN","page":2000,
  "url":"https://services2.arcgis.com/HdTo6HJqh92wn4D8/arcgis/rest/services/Parcels_view/FeatureServer/0",
  "where":"LUDesc LIKE '%VACANT%'",
  "map":{"owner":"Owner","owner_mailing":["OwnAddr1","OwnAddr2","OwnAddr3"],"mail_city":"OwnCity","mail_state":"OwnState",
         "mail_zip":"OwnZip","address":"PropAddr","city":"PropCity","zip":"PropZip","apn":"STANPAR",
         "acreage":"Acres","land_use":"LUDesc","lat":"Lat","lng":"Lon"}},
 {"county":"Hamilton","state":"TN","page":1000,
  "url":"https://mapsdev.hamiltontn.gov/hcwa03/rest/services/Live_Parcels/MapServer/0",
  "where":"BUILDVALUE=0",
  "map":{"owner":"OWNERNAME1","owner_mailing":["MASTNUM","MADIRPFX","MASTNAME","MATYPESFX","MALINE2"],
         "mail_city":"MACITY","mail_state":"MASTATE","mail_zip":"MAZIP","address":"ADDRESS","apn":"GISLINK",
         "acreage":"CALCACRES","land_use":"CURRENTUSE"}},
 {"county":"Sevier","state":"TN","page":2000,
  "url":"https://services1.arcgis.com/Qu4yM4JJvNoC2GKw/arcgis/rest/services/Sevier_County_Parcels_View_Layer/FeatureServer/0",
  "where":"IMPVAL=0",
  "map":{"owner":"OWNER","owner_mailing":"MAILADDR","mail_city":"MAILCITY","mail_state":"STATE","mail_zip":"ZIP",
         "address":"ADDRESS","apn":"PARID","acreage":"CAMADEEDAC"}},
 {"county":"Beaufort","state":"SC","page":1000,
  "url":"https://gis.beaufortcountysc.gov/server/rest/services/ArchiveParcels/MapServer/14",
  "where":"ClassCode LIKE '%Vac%'",
  "map":{"owner":"Owner1","owner_mailing":"MailingAdd","mail_city":"City","mail_state":"State","mail_zip":"ZIP",
         "address":"SitusAddre","apn":"PIN","acreage":"GIS_ACRES","land_use":"ClassCode"}},
 {"county":"Pickens","state":"SC","page":2000,
  "url":"https://services1.arcgis.com/59960rq18IxUcAVI/arcgis/rest/services/Pickens_Open_data/FeatureServer/6",
  "where":"IMPVAC='Vacant'",
  "map":{"owner":"NAME1","owner_mailing":"ADD1","mail_city":"CITY","mail_state":"STATE","mail_zip":"ZIP",
         "address":"LOCADD","city":"LOCCITY","zip":"LOCZIP","apn":"PIN","acreage":"ACRES","land_use":"ZONINGDESC"}},
 {"county":"Buncombe","state":"NC","page":2000,
  "url":"https://services6.arcgis.com/VLA0ImJ33zhtGEaP/arcgis/rest/services/Property_2025/FeatureServer/0",
  "where":"Improved='N'",
  "map":{"owner":"owner","owner_mailing":"Address","mail_city":"CityName","mail_state":"State","mail_zip":"Zipcode",
         "address":["HouseNumber","direction","streetname","StreetType"],"city":"City","apn":"pinnum",
         "acreage":"Acreage","land_use":"Class"}},
 {"county":"Wake","state":"NC","page":1000,
  "url":"https://maps.wake.gov/arcgis/rest/services/Property/Parcels/MapServer/0","where":"BLDG_VAL=0",
  "map":{"owner":"OWNER","owner_mailing":["ADDR1","ADDR2","ADDR3"],"address":"SITE_ADDRESS","city":"CITY_DECODE",
         "zip":"ZIPNUM","apn":"PIN_NUM","acreage":"DEED_ACRES","land_use":"LAND_CLASS_DECODE"}},
 {"county":"Mecklenburg","state":"NC","page":2000,
  "url":"https://meckgis.mecklenburgcountync.gov/server/rest/services/TaxParcel_Camaownershipvalues/FeatureServer/0",
  "where":"amt_netbldgvalue=0",
  "map":{"owner":"full_owner_name","owner_mailing":["txt_mailaddr1","txt_mailaddr2"],"mail_city":"txt_city",
         "mail_state":"txt_state","mail_zip":"txt_zipcode","address":"situsaddress1","apn":"pid",
         "acreage":"num_totalac","land_use":"txt_propertyuse_desc"}},
 {"county":"Onslow","state":"NC","page":1000,
  "url":"https://gismaps.onslowcountync.gov/server/rest/services/WEB_PUBLICATIONS/County_Map_Layers/MapServer/0",
  "where":"FINALFULLBUILDINGVALUE=0",
  "map":{"owner":"OWNER1","owner_mailing":["ADDRLINE1","ADDRLINE2","ADDRLINE3"],"address":"PHYSICALADDRESS",
         "city":"PHYSICALCITY","zip":"PHYSICALZIP","apn":"PIN","acreage":"ACRES","land_use":"LANDTYPE"}},
 {"county":"New Hanover","state":"NC","page":1000,
  "url":"https://gis.nhcgov.com/server/rest/services/Layers/IASTAX/FeatureServer/1","where":"APRBLDG=0",
  "map":{"owner":"OWN1","owner_mailing":["OWNER_ADDR1","OWNER_ADDR2","OWNER_ADDR3"],
         "address":["ADRNO","ADRDIR","ADRSTR","ADRSUF"],"city":"CITYNAME","apn":"PARID","acreage":"ACRES","land_use":"LUC"}},
 {"county":"Johnston","state":"NC","page":2000,
  "url":"https://services.arcgis.com/rD2ylXRs80UroD90/arcgis/rest/services/Johnston_County_NC_Parcels_2020/FeatureServer/0",
  "where":"USE_CODE='Vacant'",
  "map":{"owner":"NAME1","owner_mailing":["ADDRESS1","ADDRESS2"],"mail_city":"CITY","mail_state":"STATE",
         "mail_zip":"ZIPCODE","apn":"PIN","acreage":"ASSES_ACRG","land_use":"USE_CODE"}},
 {"county":"Benton","state":"AR","page":1000,
  "url":"https://gis.bentonvillear.com/arcgis/rest/services/Base_map/Benton_County_Data/MapServer/2","where":"TYPE_ IN ('RV','AV','CV')",
  "map":{"owner":"OW_NAME","owner_mailing":"OW_ADD","address":"PH_ADD","apn":"PARCELID","acreage":"ACRE_AREA","land_use":"TYPE_"}},
 {"county":"Sussex","state":"DE","page":1000,
  "url":"https://map.sussexcountyde.gov/trdserver/rest/services/Geographic_Information_Office/Parcels_PIN/MapServer/1",
  "where":"APRBLDG='0'",
  "map":{"owner":"FULLNAME","owner_mailing":"MAILINGADDRESS","mail_city":"CITY","mail_state":"STATE","mail_zip":"ZIPCODE",
         "apn":"PIN","land_use":"LUC"}},
]

def main(only=None):
    rows=[]; seen=set()
    for cfg in C:
        if only and cfg["county"] not in only: continue
        print("Pulling",cfg["county"],flush=True)
        try: H.pull(cfg,rows,seen)
        except Exception as e: print("  FATAL",cfg["county"],e)
    with open(H.OUT,"w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=H.HEADER); w.writeheader()
        for r in rows: w.writerow(r)
    c=Counter(r["county"] for r in rows)
    print("=== TALLY ===")
    for k,v in c.most_common(): print(f"  {k}: {v}")
    print("TOTAL",len(rows),"->",H.OUT)

if __name__=="__main__": main(sys.argv[1:] or None)
