from __future__ import annotations
import argparse,csv
from datetime import datetime
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
def main():
 ap=argparse.ArgumentParser(description='Create nearest Sentinel-1/Sentinel-2 matchup candidates; no shoreline is extracted.')
 ap.add_argument('--max-hours',type=float,default=24);args=ap.parse_args()
 src=ROOT/'Data/Manifests/sar_optical_scene_catalog.csv'
 if not src.exists():raise SystemExit('Run Scripts/03_catalog_sar_optical_scenes.py first.')
 d=pd.read_csv(src);out=[]
 for site,g in d.groupby('site_id'):
  s1=g[g.sensor=='S1'].copy();s2=g[g.sensor=='S2'].copy()
  s1['t']=pd.to_datetime(s1.acquisition_utc,utc=True);s2['t']=pd.to_datetime(s2.acquisition_utc,utc=True)
  for _,a in s1.iterrows():
   if s2.empty:continue
   dif=(s2.t-a.t).abs().dt.total_seconds()/3600; idx=dif.idxmin(); b=s2.loc[idx]; gap=float(dif.loc[idx])
   if gap<=args.max_hours:
    out.append({'site_id':site,'sentinel1_id':a.item_id,'sentinel1_utc':a.acquisition_utc,'sentinel2_id':b.item_id,'sentinel2_utc':b.acquisition_utc,'absolute_time_gap_hours':round(gap,3),'s1_orbit':a.orbit_state,'s1_relative_orbit':a.relative_orbit,'s2_cloud_percent':b.cloud_percent,'pair_status':'candidate_only'})
 dst=ROOT/'Data/Manifests/sar_optical_nearest_pairs.csv'
 pd.DataFrame(out).sort_values(['site_id','absolute_time_gap_hours']).to_csv(dst,index=False,encoding='utf-8-sig')
 print(f'Paires candidates <= {args.max_hours:g} h : {len(out)}; {dst}')
 print('Ces rapprochements temporels ne sont pas des observations simultanées et aucune waterline n’est validée.')
if __name__=='__main__':main()
