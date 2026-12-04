from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
POINTS=ROOT/"Results/QC/Event_Scenes/S1_Candidate_Waterlines/s1_candidate_transitions_UTM29N.csv.gz"
REVIEW=ROOT/"Results/QC/Event_Scenes/Visual_Review/event_scene_visual_review_template.csv"
EVENTS=ROOT/"Results/Tables/Storm_Events/storm_event_pilot_one_per_year.csv"
OUT=ROOT/"Results/Tables/Storm_Events/S1_Optical_PrePost_Candidate_Change"
BLOCK=250.0; NBOOT=2000; SEED=20261204
def main():
    for p in (POINTS,REVIEW,EVENTS):
        if not p.exists():raise SystemExit(f"Required input missing: {p}")
    OUT.mkdir(parents=True,exist_ok=True)
    points=pd.read_csv(POINTS,low_memory=False)
    review=pd.read_csv(REVIEW,low_memory=False)
    events=pd.read_csv(EVENTS,low_memory=False)
    accepted=review[(review.sensor.astype(str).str.upper()=="S1")&(review.visual_decision_ACCEPT_REJECT.astype(str).str.upper()=="ACCEPT")]
    records=[]; detail=[]; rng=np.random.default_rng(SEED)
    for ev in events.to_dict("records"):
        eid=str(ev["event_id"])
        er=accepted[accepted.event_id.astype(str)==eid]
        for pol in ("VV","VH"):
            chosen={}
            for role in ("S1_PRE","S1_POST"):
                rr=er[er.role==role]
                cand=[]
                for r in rr.to_dict("records"):
                    d=points[(points.item_id.astype(str)==str(r["item_id"]))&(points.polarization==pol)].drop_duplicates("row")
                    if not d.empty:cand.append((str(r["acquisition_utc"]),str(r["item_id"]),d))
                chosen[role]=cand[0] if len(cand)==1 else (min(cand,key=lambda x:x[0]) if cand else None)
            pre,post=chosen["S1_PRE"],chosen["S1_POST"]
            rec={"event_id":eid,"polarization":pol,"peak_VHM0_m":ev.get("peak_VHM0_m",np.nan)}
            if pre is None or post is None:
                rec.update({"status":"NO_SUPPORTED_PAIR","paired_rows":0})
                records.append(rec);continue
            a=pre[2][["row","easting_utm29_m","northing_utm29_m"]].rename(columns={"easting_utm29_m":"pre_easting_m","northing_utm29_m":"northing_m"})
            b=post[2][["row","easting_utm29_m"]].rename(columns={"easting_utm29_m":"post_easting_m"})
            pair=a.merge(b,on="row",how="inner",validate="one_to_one")
            if pair.empty:
                rec.update({"status":"NO_COMMON_ROWS","paired_rows":0})
                records.append(rec);continue
            pair["shift_m"]=pair.post_easting_m-pair.pre_easting_m
            pair["alongshore_block"]=np.floor(pair.northing_m/BLOCK).astype(int)
            pair["event_id"]=eid;pair["polarization"]=pol;pair["pre_item_id"]=pre[1];pair["post_item_id"]=post[1]
            pair["pre_date"]=pre[0][:10];pair["post_date"]=post[0][:10]
            detail.append(pair)
            blocks=pair.groupby("alongshore_block").shift_m.median().to_numpy(float)
            nb=len(blocks)
            boot=np.array([np.median(rng.choice(blocks,size=nb,replace=True)) for _ in range(NBOOT)]) if nb>=3 else np.array([])
            rec.update({"status":"PAIRED_CANDIDATE_POSITIONS","pre_item_id":pre[1],"post_item_id":post[1],
                "pre_date":pre[0][:10],"post_date":post[0][:10],
                "scene_interval_days":(pd.to_datetime(post[0],utc=True)-pd.to_datetime(pre[0],utc=True)).total_seconds()/86400,
                "paired_rows":int(pair.row.nunique()),"alongshore_blocks_250m":nb,
                "median_shift_all_rows_m":float(pair.shift_m.median()),
                "median_250m_block_shift_m":float(np.median(blocks)),
                "block_bootstrap_low_m":float(np.quantile(boot,.025)) if nb>=3 else np.nan,
                "block_bootstrap_high_m":float(np.quantile(boot,.975)) if nb>=3 else np.nan,
                "VV_VH_agreement":"separate polarization; compare audit table"})
            records.append(rec)
    summ=pd.DataFrame(records)
    table=OUT/"s1_event_pre_post_candidate_displacement_by_polarization.csv"
    summ.to_csv(table,index=False,encoding="utf-8-sig")
    detail_path=OUT/"s1_event_pre_post_candidate_displacement_by_row.csv.gz"
    pd.concat(detail,ignore_index=True).to_csv(detail_path,index=False,compression="gzip",encoding="utf-8") if detail else pd.DataFrame().to_csv(detail_path,index=False,compression="gzip")
    fig,axes=plt.subplots(1,2,figsize=(12,7),sharey=True,constrained_layout=True)
    order=events.sort_values("event_start_utc").event_id.astype(str).tolist()
    for ax,pol,color in zip(axes,("VV","VH"),("#0072B2","#D55E00")):
        q=summ[(summ.polarization==pol)&(summ.status=="PAIRED_CANDIDATE_POSITIONS")].set_index("event_id")
        ax.axvline(0,color="#555",ls="--",lw=1)
        for yi,eid in enumerate(order):
            if eid not in q.index:continue
            r=q.loc[eid]
            ax.plot([r.block_bootstrap_low_m,r.block_bootstrap_high_m],[yi,yi],color=color,lw=2)
            ax.scatter(r.median_250m_block_shift_m,yi,color=color,s=30,zorder=3)
        ax.set_title(f"Sentinel-1 {pol}")
        ax.set_xlabel("Post minus pre candidate position (m; eastward = landward)")
        ax.grid(axis="x",alpha=.25)
    axes[0].set_yticks(range(len(order)));axes[0].set_yticklabels(order)
    fig.suptitle("Descriptive Sentinel-1 pre/post candidate waterline displacement")
    png=OUT/"Figure_S1_event_pre_post_candidate_displacement.png"
    pdf=OUT/"Figure_S1_event_pre_post_candidate_displacement.pdf"
    fig.savefig(png,dpi=220);fig.savefig(pdf);plt.close(fig)
    caption=("Figure. Post-minus-pre displacement in Sentinel-1 candidate waterline positions, estimated separately from VV and VH source-intensity masks. "
      "Points are medians of 250 m alongshore-block medians; bars are 95% alongshore block-bootstrap intervals conditional on the chosen scenes and segmentation. "
      "Positive values denote eastward (landward) displacement. The COG intensity values were not calibrated to sigma0/gamma0; polarization, tide, wind, incidence geometry and geolocation effects remain. These are not validated shorelines or causal storm effects.")
    (OUT/"figure_caption_EN.txt").write_text(caption+"\n",encoding="utf-8")
    meta={"events":int(len(events)),"event_polarization_pairs":int(len(summ)),
          "supported_pairs":int((summ.status=="PAIRED_CANDIDATE_POSITIONS").sum()),
          "block_width_m":BLOCK,"bootstrap_replicates":NBOOT,"seed":SEED,
          "interpretation":"Descriptive candidate displacement only; VV and VH are not fused and no causal or validation claim is supported.",
          "outputs":{"summary":str(table),"rows":str(detail_path),"figure_png":str(png),"figure_pdf":str(pdf)}}
    (OUT/"analysis_metadata.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    print("Sentinel-1 pre/post candidate displacement complete; source rasters and review decisions were read only.")
    print(f"Supported event/polarization pairs: {meta['supported_pairs']}/{meta['event_polarization_pairs']}")
    print(f"Summary: {table}")
    print(f"Figure: {png} and PDF")
    print("VV and VH estimates remain separate descriptive candidates.")
if __name__=="__main__":main()
