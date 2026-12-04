from __future__ import annotations
import csv,json,time
from datetime import datetime,timezone
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1]
BASE='https://stac.dataspace.copernicus.eu/v1/search'
COLLECTIONS={'sentinel-1-grd':'S1','sentinel-2-l2a':'S2'}
def next_pages(body):
 url=BASE; method='POST'; payload=body
 while url:
  r=requests.post(url,json=payload,timeout=90) if method=='POST' else requests.get(url,timeout=90)
  r.raise_for_status(); data=r.json()
  for feature in data.get('features',[]): yield feature
  link=next((x for x in data.get('links',[]) if x.get('rel')=='next'),None)
  if link:
   url=link['href'];method=link.get('method','GET').upper();payload=link.get('body') or {}
  else:url=None
def main():
 cfg=json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))
 with (ROOT/'Data/Manifests/candidate_sites.csv').open(newline='',encoding='utf-8-sig') as f: sites=[r for r in csv.DictReader(f) if r['status']=='initial_inventory' and r['west']]
 out=ROOT/'Data/Manifests/sar_optical_scene_catalog.csv'; old={}
 if out.exists():
  with out.open(newline='',encoding='utf-8-sig') as f:
   old={(r['site_id'],r['collection'],r['item_id']):r.get('selected','NO') for r in csv.DictReader(f)}
 rows=[]
 for site in sites:
  bbox=[float(site[k]) for k in ['west','south','east','north']]
  for collection,sensor in COLLECTIONS.items():
   body={'collections':[collection],'bbox':bbox,'datetime':f"{cfg['date_start']}T00:00:00Z/{cfg['date_end']}T23:59:59Z",'limit':100}
   count=0
   for item in next_pages(body):
    p=item.get('properties',{});when=p.get('datetime','')
    assets=item.get('assets') or {}
    extras={k:p.get(k) for k in ['platform','eo:cloud_cover','sar:instrument_mode','sar:polarizations','sar:frequency_band','sat:orbit_state','sat:relative_orbit']}
    key=(site['site_id'],collection,item['id'])
    rows.append({'site_id':site['site_id'],'sensor':sensor,'collection':collection,'item_id':item['id'],'acquisition_utc':when,'acquisition_date':when[:10],'platform':p.get('platform',''),'cloud_percent':p.get('eo:cloud_cover',''),'orbit_state':p.get('sat:orbit_state',''),'relative_orbit':p.get('sat:relative_orbit',''),'sar_mode':p.get('sar:instrument_mode',''),'polarizations':json.dumps(p.get('sar:polarizations',''),ensure_ascii=False),'assets_json':json.dumps({k:v.get('href','') for k,v in assets.items()},ensure_ascii=False),'selected':old.get(key,'NO')})
    count+=1
   print(f"{site['site_id']} {sensor}: {count} catalogue items",flush=True)
 rows.sort(key=lambda r:(r['site_id'],r['acquisition_utc'],r['sensor'],r['item_id']))
 out.parent.mkdir(parents=True,exist_ok=True)
 fields=list(rows[0]) if rows else ['site_id','sensor','collection','item_id','acquisition_utc','acquisition_date','platform','cloud_percent','orbit_state','relative_orbit','sar_mode','polarizations','assets_json','selected']
 with out.open('w',newline='',encoding='utf-8-sig') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 print(f"Inventaire terminé : {len(rows)} articles STAC; {out}")
 print('Lecture seule : aucun asset téléchargé. Vérifier les dates/empreintes et compléter les géométries des autres sites avant de les activer.')
if __name__=='__main__':main()
