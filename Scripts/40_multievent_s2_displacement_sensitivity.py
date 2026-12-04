from __future__ import annotations
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd
from pyproj import Transformer

ROOT=Path(__file__).resolve().parents[1]
POINTS=ROOT/"Results/QC/Event_Scenes/MultiEvent_S2_Candidate_Waterlines/s2_candidate_transition_points_WGS84.geojson"
ROLES=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/accepted_multievent_s2_event_role_assignments.csv"
EVENTS=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/multievent_s2_event_pair_support.csv"
OUT=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change"
TOLS=(10,20,30,50,100)
BLOCKS=(100.0,250.0,500.0,750.0)
MIN_SEGMENT_ROWS=8
MAX_GAP=2
NBOOT=2000
SEED=20261203

def main():
    for p in (POINTS,ROLES,EVENTS):
        if not p.exists(): raise SystemExit(f"Missing input: {p}")
    OUT.mkdir(parents=True,exist_ok=True)
    features=json.loads(POINTS.read_text(encoding="utf-8")).get("features",[])
    roles=pd.read_csv(ROLES,low_memory=False)
    events=pd.read_csv(EVENTS,low_memory=False)
    to_xy=Transformer.from_crs("EPSG:4326","EPSG:32629",always_xy=True)
    by_scene=defaultdict(lambda: defaultdict(dict))
    for f in features:
        pr=f.get("properties",{}); c=f.get("geometry",{}).get("coordinates")
        if c is None: continue
        x,y=to_xy.transform(float(c[0]),float(c[1]))
        by_scene[str(pr["item_id"])][str(pr["method"])].setdefault(int(pr["row"]),(float(x),float(y)))
    role_lookup=defaultdict(list)
    for r in roles.to_dict("records"):
        role_lookup[str(r["event_id"]),str(r["role"])].append({
            "item_id":str(r["item_id"]),
            "acquisition_utc":str(r["acquisition_utc"]),
            "gap_hours":float(r["hours_from_event_boundary"]) if pd.notna(r["hours_from_event_boundary"]) else np.nan
        })
    scene_positions={}
    for item, methods in by_scene.items():
        rows=sorted(set().union(*(set(v) for v in methods.values())))
        for tol in TOLS:
            candidates=[]
            for row in rows:
                vals={m:d[row] for m,d in methods.items() if row in d}
                if len(vals)<2: continue
                pairs=[(abs(a[1][0]-b[1][0]),a[0],b[0]) for a,b in combinations(vals.items(),2)]
                sep,m1,m2=min(pairs)
                if sep>tol: continue
                if len(vals)>=3 and max(v[0] for v in vals.values())-min(v[0] for v in vals.values())<=tol:
                    x=float(np.median([v[0] for v in vals.values()])); y=float(np.median([v[1] for v in vals.values()]))
                    contributors="+".join(sorted(vals))
                else:
                    x=float((vals[m1][0]+vals[m2][0])/2); y=float((vals[m1][1]+vals[m2][1])/2)
                    contributors="+".join(sorted((m1,m2)))
                candidates.append((row,x,y,sep,contributors))
            # Keep only connected-enough alongshore runs, matching the 30 m primary export.
            chunks=[]; cur=[]
            for pt in candidates:
                if cur and pt[0]-cur[-1][0]>MAX_GAP+1:
                    if len(cur)>=MIN_SEGMENT_ROWS: chunks.extend(cur)
                    cur=[]
                cur.append(pt)
            if len(cur)>=MIN_SEGMENT_ROWS: chunks.extend(cur)
            scene_positions[item,tol]={pt[0]:pt for pt in chunks}

    rows_out=[]
    rng=np.random.default_rng(SEED)
    for ev in events.to_dict("records"):
        eid=str(ev["event_id"])
        for tol in TOLS:
            selected={}
            for role in ("PRE","POST"):
                candidates=[]
                for rr in role_lookup.get((eid,role),[]):
                    positions=scene_positions.get((rr["item_id"],tol),{})
                    if positions and np.isfinite(rr["gap_hours"]):
                        candidates.append((rr["gap_hours"],rr["acquisition_utc"],rr["item_id"],positions))
                selected[role]=min(candidates,key=lambda x:(x[0],x[1])) if candidates else None
            pre,post=selected["PRE"],selected["POST"]
            if pre is None or post is None:
                rows_out.append({"event_id":eid,"agreement_tolerance_m":tol,"block_width_m":np.nan,
                    "status":"NO_SUPPORTED_PRE_POST_PAIR","pre_scene":pre[2] if pre else "",
                    "post_scene":post[2] if post else ""})
                continue
            common=sorted(set(pre[3])&set(post[3]))
            if not common:
                rows_out.append({"event_id":eid,"agreement_tolerance_m":tol,"block_width_m":np.nan,
                    "status":"NO_COMMON_ROWS","pre_scene":pre[2],"post_scene":post[2]})
                continue
            data=[]
            for row in common:
                a,b=pre[3][row],post[3][row]
                data.append((row,(a[2]+b[2])/2,b[1]-a[1]))
            df=pd.DataFrame(data,columns=["row","northing_m","shift_m"])
            for width in BLOCKS:
                # Script 47 verifies that northing tracks the 10 m raster-row
                # axis; these projected-coordinate bins are contiguous row blocks.
                df["block"]=np.floor(df.northing_m/width).astype(int)
                bm=df.groupby("block").shift_m.median().to_numpy(float)
                nb=len(bm)
                boot=np.array([np.median(rng.choice(bm,size=nb,replace=True)) for _ in range(NBOOT)]) if nb>=3 else []
                rows_out.append({
                    "event_id":eid,"agreement_tolerance_m":tol,"block_width_m":width,
                    "status":"PAIRED_CANDIDATE_POSITIONS","pre_scene":pre[2],"post_scene":post[2],
                    "pre_date":pre[1][:10],"post_date":post[1][:10],
                    "pre_gap_hours":pre[0],"post_gap_hours":post[0],
                    "scene_interval_days":(pd.to_datetime(post[1],utc=True)-pd.to_datetime(pre[1],utc=True)).total_seconds()/86400,
                    "paired_rows":len(common),"alongshore_blocks":nb,
                    "median_all_rows_shift_m":float(df.shift_m.median()),
                    "median_block_shift_m":float(np.median(bm)),
                    "bootstrap_low_m":float(np.quantile(boot,.025)) if nb>=3 else np.nan,
                    "bootstrap_high_m":float(np.quantile(boot,.975)) if nb>=3 else np.nan,
                    "bootstrap_replicates":NBOOT if nb>=3 else 0
                })
    out=pd.DataFrame(rows_out)
    table=OUT/"s2_event_displacement_tolerance_blockwidth_sensitivity.csv"
    out.to_csv(table,index=False,encoding="utf-8-sig")
    metadata={"agreement_tolerances_m":list(TOLS),"alongshore_block_widths_m":list(BLOCKS),
        "bootstrap_replicates":NBOOT,"seed":SEED,"minimum_segment_rows":MIN_SEGMENT_ROWS,
        "maximum_bridged_row_gap":MAX_GAP,"output":str(table),
        "spatial_block_axis":"Projected northing; Script 47 verifies that northing changes by approximately -10 m per 10 m raster row for all paired events.",
        "interpretation":"This assesses method-agreement tolerance and alongshore block-width sensitivity conditional on the selected scenes. It does not propagate tide, runup, image geolocation, storm attribution or scene-selection uncertainty."}
    (OUT/"s2_event_displacement_sensitivity_metadata.json").write_text(json.dumps(metadata,indent=2),encoding="utf-8")
    print("Agreement-tolerance and spatial-block sensitivity complete; sources and candidate positions were read only.")
    for tol,g in out.groupby("agreement_tolerance_m"):
        good=g[g.status=="PAIRED_CANDIDATE_POSITIONS"]
        event_count=good.event_id.nunique()
        print(f"  {int(tol)} m tolerance: supported events={event_count}; supported event/block-width estimates={len(good)}")
    print(f"Sensitivity table: {table}")
    print("Sensitivity intervals are conditional and descriptive; do not interpret as full uncertainty or causal evidence.")

if __name__=="__main__":main()

