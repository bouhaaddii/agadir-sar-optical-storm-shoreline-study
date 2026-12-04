from __future__ import annotations
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
IN=ROOT/"Results/QC/Event_Scenes/S1_Candidate_Waterlines/s1_candidate_transitions_UTM29N.csv.gz"
OUT=ROOT/"Results/QC/Event_Scenes/S1_Candidate_Waterlines/Polarization_Agreement"
def main():
    if not IN.exists():raise SystemExit(f"Candidate row table missing: {IN}")
    OUT.mkdir(parents=True,exist_ok=True)
    d=pd.read_csv(IN,low_memory=False)
    d["easting_utm29_m"]=pd.to_numeric(d.easting_utm29_m,errors="coerce")
    d["row"]=pd.to_numeric(d.row,errors="coerce")
    p=d.pivot_table(index=["item_id","acquisition_utc","event_id","event_role","row"],columns="polarization",values="easting_utm29_m",aggfunc="median").reset_index()
    p=p.dropna(subset=["VV","VH"]).copy()
    p["vv_minus_vh_m"]=p.VV-p.VH
    records=[]
    for keys,g in p.groupby(["item_id","acquisition_utc","event_id","event_role"],sort=True):
        x=g.vv_minus_vh_m.to_numpy(float)
        rec={"item_id":keys[0],"acquisition_utc":keys[1],"event_id":keys[2],"event_role":keys[3],
             "paired_rows":len(x),"median_VV_minus_VH_m":float(np.median(x)),
             "median_absolute_difference_m":float(np.median(np.abs(x))),
             "p90_absolute_difference_m":float(np.quantile(np.abs(x),.9)),
             "p95_absolute_difference_m":float(np.quantile(np.abs(x),.95))}
        for tol in (10,20,50,100):rec[f"fraction_rows_within_{tol}m"]=float(np.mean(np.abs(x)<=tol))
        records.append(rec)
    out=pd.DataFrame(records).sort_values("acquisition_utc")
    table=OUT/"s1_vv_vh_candidate_boundary_agreement.csv"
    out.to_csv(table,index=False,encoding="utf-8-sig")
    fig,ax=plt.subplots(figsize=(9.5,8),constrained_layout=True)
    q=out.sort_values("acquisition_utc").reset_index(drop=True)
    for i,r in q.iterrows():
        g=p[(p.item_id==r.item_id)]
        lo,hi=np.quantile(g.vv_minus_vh_m,[.1,.9])
        ax.plot([lo,hi],[i,i],color="#4477aa",lw=2)
        ax.scatter(r.median_VV_minus_VH_m,i,color="#cc3311",s=24,zorder=3)
    ax.axvline(0,color="#555",lw=1,ls="--")
    ax.set_yticks(range(len(q)))
    ax.set_yticklabels([f"{r.event_id} {r.event_role} | {str(r.acquisition_utc)[:10]}" for r in q.itertuples()],fontsize=8)
    ax.set_xlabel("VV minus VH candidate boundary easting (m)")
    ax.set_title("Sentinel-1 polarization boundary agreement")
    ax.grid(axis="x",alpha=.25)
    fig_path=OUT/"Figure_S1_VV_VH_boundary_agreement.png"
    pdf_path=OUT/"Figure_S1_VV_VH_boundary_agreement.pdf"
    fig.savefig(fig_path,dpi=220);fig.savefig(pdf_path);plt.close(fig)
    caption=("Figure. Within-scene difference between the VV and VH candidate waterline eastings at matched raster rows. "
             "Red points denote the median; blue bars span the 10th–90th percentiles alongshore and represent spatial dispersion, not confidence intervals. "
             "Candidates are derived from uncalibrated source-intensity Otsu masks and do not constitute validation.")
    (OUT/"figure_caption_EN.txt").write_text(caption+"\n",encoding="utf-8")
    note=("Comparaison VV/VH calculée sur les rangées communes d'une même scène. Le signe VV−VH indique la différence est-ouest; les percentiles décrivent la variabilité spatiale. "
          "Ce n'est pas une incertitude probabiliste et les lignes restent candidates issues des valeurs source non calibrées. Une divergence importante impose de garder les polarisations séparées.")
    (OUT/"interpretation_notes_FR.txt").write_text(note+"\n",encoding="utf-8")
    print("Read-only Sentinel-1 VV/VH candidate-boundary agreement audit complete.")
    print(f"Scene-role pairs: {len(out)}; common rows: {len(p)}")
    print(f"Median absolute VV/VH separation: {out.median_absolute_difference_m.median():.1f} m")
    print(f"Pairs with median absolute separation >50 m: {(out.median_absolute_difference_m>50).sum()}")
    print(f"Table: {table}")
    print(f"Figure: {fig_path} and PDF")
    print("Spatial spread is not a confidence interval; do not merge polarizations automatically.")
if __name__=="__main__":main()
