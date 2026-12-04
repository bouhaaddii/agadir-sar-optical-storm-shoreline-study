from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
EVENTS=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/multievent_s2_event_pair_support.csv"
ROLES=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/accepted_multievent_s2_event_role_assignments.csv"
POSITIONS=ROOT/"Results/QC/Event_Scenes/MultiEvent_S2_Candidate_Waterlines/Method_Agreement/s2_candidate_method_consensus_30m_positions.csv"
OUT=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change"
BOOTSTRAPS=2000
SEED=20261202
BLOCK_WIDTH_M=250.0

def main():
    for p in (EVENTS,ROLES,POSITIONS):
        if not p.exists(): raise SystemExit(f"Required input missing: {p}")
    OUT.mkdir(parents=True,exist_ok=True)
    events=pd.read_csv(EVENTS,low_memory=False)
    roles=pd.read_csv(ROLES,low_memory=False)
    positions=pd.read_csv(POSITIONS,low_memory=False)
    positions=positions[positions["event_role"].isin(["PRE","POST"])].copy()
    positions["row"]=pd.to_numeric(positions["row"],errors="coerce")
    positions["easting_utm29_m"]=pd.to_numeric(positions["easting_utm29_m"],errors="coerce")
    positions["northing_utm29_m"]=pd.to_numeric(positions["northing_utm29_m"],errors="coerce")
    positions=positions.dropna(subset=["row","easting_utm29_m","northing_utm29_m"])
    roles["hours_from_event_boundary"]=pd.to_numeric(roles["hours_from_event_boundary"],errors="coerce")
    rng=np.random.default_rng(SEED)
    summary=[]
    pair_frames=[]
    for ev in events.to_dict("records"):
        eid=str(ev["event_id"])
        record={"event_id":eid,"event_start_utc":ev["event_start_utc"],"event_end_utc":ev["event_end_utc"],
                "event_peak_utc":ev.get("event_peak_utc",""),"peak_VHM0_m":ev.get("event_peak_VHM0_m",np.nan),
                "threshold_m":ev.get("event_threshold_m",np.nan)}
        selected={}
        for role_name in ("PRE","POST"):
            rr=roles[(roles.event_id.astype(str)==eid)&(roles.role==role_name)].copy()
            candidates=[]
            for row in rr.to_dict("records"):
                item=str(row["item_id"])
                pp=positions[(positions.item_id.astype(str)==item)&(positions.event_id.astype(str)==eid)&(positions.event_role==role_name)]
                pp=pp.drop_duplicates("row")
                if not pp.empty and pd.notna(row.get("hours_from_event_boundary")):
                    candidates.append((float(row["hours_from_event_boundary"]),str(row["acquisition_utc"]),item,pp))
            if candidates:
                gap,acq,item,pp=min(candidates,key=lambda x:(x[0],x[1]))
                selected[role_name]=(gap,acq,item,pp)
                record[f"{role_name.lower()}_supported_scene"]=item
                record[f"{role_name.lower()}_date"]=acq[:10]
                record[f"{role_name.lower()}_boundary_gap_hours"]=gap
                record[f"{role_name.lower()}_candidate_rows"]=int(pp.row.nunique())
            else:
                selected[role_name]=None
                record[f"{role_name.lower()}_supported_scene"]=""
                record[f"{role_name.lower()}_date"]=""
                record[f"{role_name.lower()}_boundary_gap_hours"]=np.nan
                record[f"{role_name.lower()}_candidate_rows"]=0
        pre,post=selected["PRE"],selected["POST"]
        if pre is None or post is None:
            record.update({"status":"NO_SUPPORTED_PRE_POST_PAIR","paired_rows":0,"alongshore_blocks":0})
            summary.append(record)
            continue
        p0=pre[3][["row","easting_utm29_m","northing_utm29_m","methods_contributing","pair_separation_m"]].rename(
            columns={"easting_utm29_m":"pre_easting_m","northing_utm29_m":"northing_m","methods_contributing":"pre_methods","pair_separation_m":"pre_method_separation_m"})
        p1=post[3][["row","easting_utm29_m","northing_utm29_m","methods_contributing","pair_separation_m"]].rename(
            columns={"easting_utm29_m":"post_easting_m","northing_utm29_m":"post_northing_m","methods_contributing":"post_methods","pair_separation_m":"post_method_separation_m"})
        pair=p0.merge(p1,on="row",how="inner",validate="one_to_one",suffixes=("_pre","_post"))
        if pair.empty:
            record.update({"status":"NO_COMMON_ALONGSHORE_ROWS","paired_rows":0,"alongshore_blocks":0})
            summary.append(record); continue
        pair["event_id"]=eid
        pair["pre_item_id"]=pre[2];pair["post_item_id"]=post[2]
        pair["pre_acquisition_utc"]=pre[1];pair["post_acquisition_utc"]=post[1]
        pair["pre_boundary_gap_hours"]=pre[0];pair["post_boundary_gap_hours"]=post[0]
        pair["waterline_shift_post_minus_pre_m"]=pair["post_easting_m"]-pair["pre_easting_m"]
        # The extractor scans cross-shore columns once per 10 m raster row.
        # Script 47 verifies northing = intercept - 10 m * row (R2 ~= 1) for
        # every paired event, so projected northing bins are contiguous blocks
        # along the raster-row sampling axis used for these candidate lines.
        pair["alongshore_block_250m"]=np.floor(pair["northing_m"]/BLOCK_WIDTH_M).astype(int)
        pair["status"]="descriptive_optical_waterline_shift_unvalidated"
        pair_frames.append(pair)
        block=pair.groupby("alongshore_block_250m",as_index=False).agg(
            block_median_shift_m=("waterline_shift_post_minus_pre_m","median"),
            rows_in_block=("row","nunique"))
        nblocks=len(block)
        vals=block.block_median_shift_m.to_numpy(float)
        boot=np.array([np.median(rng.choice(vals,size=nblocks,replace=True)) for _ in range(BOOTSTRAPS)]) if nblocks>=3 else np.array([])
        record.update({
            "status":"PAIRED_CANDIDATE_POSITIONS",
            "pre_post_scene_interval_days":(pd.to_datetime(post[1],utc=True)-pd.to_datetime(pre[1],utc=True)).total_seconds()/86400,
            "paired_rows":int(pair.row.nunique()),
            "paired_alongshore_length_m":float(pair.northing_m.max()-pair.northing_m.min()),
            "alongshore_blocks":int(nblocks),
            "median_shift_all_rows_m":float(pair.waterline_shift_post_minus_pre_m.median()),
            "median_of_250m_block_medians_m":float(np.median(vals)),
            "block_bootstrap_replicates":BOOTSTRAPS if nblocks>=3 else 0,
            "block_bootstrap_95pct_low_m":float(np.quantile(boot,.025)) if nblocks>=3 else np.nan,
            "block_bootstrap_95pct_high_m":float(np.quantile(boot,.975)) if nblocks>=3 else np.nan,
            "interpretation":"positive = eastward/landward displacement; descriptive candidate-waterline difference"
        })
        summary.append(record)
    sdf=pd.DataFrame(summary)
    summary_path=OUT/"s2_event_pre_post_candidate_displacement_summary.csv"
    sdf.to_csv(summary_path,index=False,encoding="utf-8-sig")
    detail_path=OUT/"s2_event_pre_post_candidate_displacement_by_row.csv.gz"
    if pair_frames:
        pd.concat(pair_frames,ignore_index=True).to_csv(detail_path,index=False,compression="gzip",encoding="utf-8")
    else:
        pd.DataFrame().to_csv(detail_path,index=False,compression="gzip")
    fig,ax=plt.subplots(figsize=(9.5,6.5),constrained_layout=True)
    plot=sdf[sdf.status=="PAIRED_CANDIDATE_POSITIONS"].copy().sort_values("event_start_utc")
    ax.axvline(0,color="#555555",lw=1,ls="--")
    for yi,(_,r) in enumerate(plot.iterrows()):
        lo,hi=r["block_bootstrap_95pct_low_m"],r["block_bootstrap_95pct_high_m"]
        val=r["median_of_250m_block_medians_m"]
        if pd.notna(lo) and pd.notna(hi):
            ax.plot([lo,hi],[yi,yi],color="#286090",lw=2)
        ax.scatter(val,yi,color="#d95f02",s=34,zorder=3)
    labels=[f"{r.event_id} | {str(r.pre_date)} → {str(r.post_date)}" for r in plot.itertuples()]
    ax.set_yticks(range(len(plot)));ax.set_yticklabels(labels,fontsize=8)
    ax.set_xlabel("Post minus pre candidate waterline position (m; positive is landward)")
    ax.set_title("Descriptive Sentinel-2 pre/post waterline displacement")
    ax.grid(axis="x",alpha=.25)
    png=OUT/"Figure_S2_event_pre_post_candidate_displacement.png"
    pdf=OUT/"Figure_S2_event_pre_post_candidate_displacement.pdf"
    fig.savefig(png,dpi=220);fig.savefig(pdf);plt.close(fig)
    caption=("Figure. Median post-minus-pre displacement of row-wise Sentinel-2 candidate waterline positions for multi-event wave-event cohort. "
             "Orange points show the median of 250 m projected-northing block medians (about 25 contiguous 10 m raster rows); blue intervals are 95% block-bootstrap intervals conditional on the selected scenes and 30 m method-agreement rule. "
             "Positive values denote eastward (landward) displacement. Acquisition gaps, water-level/runup effects, classification error, and geolocation uncertainty are not removed; values are descriptive and do not establish storm causality.")
    (OUT/"figure_caption_EN.txt").write_text(caption+"\n",encoding="utf-8")
    meta={"events":int(len(events)),"events_with_supported_pre_and_post":int((sdf.status=="PAIRED_CANDIDATE_POSITIONS").sum()),
          "events_without_supported_pair":sdf.loc[sdf.status!="PAIRED_CANDIDATE_POSITIONS","event_id"].tolist(),
          "block_width_m":BLOCK_WIDTH_M,"bootstrap_replicates":BOOTSTRAPS,"seed":SEED,
          "candidate_tolerance_m":30,"spatial_block_axis":"250 m projected-northing bands; the extractor scans cross-shore columns once per raster row, and Script 47 audits a -10 m northing increment per 10 m row (R2 approximately 1) for the paired events.","caveat":"Intervals describe alongshore block sampling conditional on candidate shorelines; they exclude tide, runup, scene selection, method, geolocation and event-attribution uncertainty.",
          "outputs":{"summary":str(summary_path),"row_pairs":str(detail_path),"figure_png":str(png),"figure_pdf":str(pdf)}}
    (OUT/"analysis_metadata.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    print("Sentinel-2 pre/post candidate displacement analysis complete; source imagery, event catalogue and candidate inputs were read only.")
    print(f"Events with supported pre/post consensus positions: {meta['events_with_supported_pre_and_post']}/{meta['events']}")
    print(f"Events lacking a supported pair: {', '.join(meta['events_without_supported_pair']) or 'none'}")
    print(f"Summary: {summary_path}")
    print(f"Row-level matched positions: {detail_path}")
    print(f"Figure: {png} and PDF")
    print("These are descriptive optical waterline differences, not validated shoreline change or proof of storm causality.")

if __name__=="__main__":
    main()



