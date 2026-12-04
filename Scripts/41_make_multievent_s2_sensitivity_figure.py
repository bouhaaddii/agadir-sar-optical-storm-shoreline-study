from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change"
INPUT=BASE/"s2_event_displacement_tolerance_blockwidth_sensitivity.csv"

def main():
    if not INPUT.exists():
        raise SystemExit(f"Required sensitivity table missing: {INPUT}")
    data=pd.read_csv(INPUT)
    paired=data[data.status.eq("PAIRED_CANDIDATE_POSITIONS")].copy()
    support=(paired.groupby("agreement_tolerance_m").event_id.nunique()
             .reindex([10,20,30,50,100],fill_value=0))
    primary=paired[paired.agreement_tolerance_m.eq(30)]
    widths=sorted(primary.block_width_m.dropna().unique())
    distributions=[primary.loc[primary.block_width_m.eq(w),"median_block_shift_m"].dropna().to_numpy() for w in widths]
    fig,axes=plt.subplots(1,2,figsize=(12,5.3),constrained_layout=True)
    ax=axes[0]
    ax.plot(support.index,support.values,color="#277da1",marker="o",lw=2.2,ms=6)
    for x,y in zip(support.index,support.values):
        ax.annotate(str(int(y)),(x,y),xytext=(0,8),textcoords="offset points",ha="center",fontsize=9)
    ax.set_xlabel("Inter-method agreement threshold (m)")
    ax.set_ylabel("Events with paired candidate positions")
    ax.set_title("A. Event support")
    ax.set_xticks([10,20,30,50,100])
    ax.set_ylim(0,max(support.values.max()+5,10))
    ax.grid(axis="y",alpha=.25)
    ax=axes[1]
    bp=ax.boxplot(distributions,tick_labels=[f"{int(w)} m\n(n={len(v)})" for w,v in zip(widths,distributions)],
                  patch_artist=True,showfliers=False,showmeans=True,
                  meanprops={"marker":"D","markerfacecolor":"#f9844a","markeredgecolor":"#f9844a","markersize":4})
    for box in bp["boxes"]:
        box.set(facecolor="#90be6d",alpha=.65)
    for median in bp["medians"]:
        median.set(color="#1d3557",linewidth=1.8)
    ax.axhline(0,color="#555555",lw=1,ls="--")
    ax.set_xlabel("Alongshore block width (30 m agreement threshold)")
    ax.set_ylabel("Event median displacement (m; positive = landward)")
    ax.set_title("B. Spatial-block sensitivity")
    ax.grid(axis="y",alpha=.25)
    fig.suptitle("Sensitivity of Sentinel-2 pre/post candidate displacement",fontsize=14,fontweight="bold")
    png=BASE/"Figure_multievent_S2_displacement_sensitivity.png"
    pdf=BASE/"Figure_multievent_S2_displacement_sensitivity.pdf"
    fig.savefig(png,dpi=240)
    fig.savefig(pdf)
    plt.close(fig)
    caption=("Figure. Sensitivity of multi-event Sentinel-2 pre/post candidate-waterline displacement. "
             "Panel A reports distinct events with shared pre/post candidate positions at each inter-method agreement threshold. "
             "Panel B shows event-level medians at a 30 m threshold across four alongshore block widths; boxes show the interquartile range, center lines the median, and diamonds the mean. "
             "Positive displacement denotes an eastward/landward shift. These are conditional optical candidate differences, not validated shoreline change or causal storm effects.")
    (BASE/"Figure_multievent_S2_displacement_sensitivity_caption_EN.txt").write_text(caption+"\n",encoding="utf-8")
    note=("La figure résume la sensibilité de l’analyse aux seuils d’accord interméthodes et à la largeur des blocs le long du rivage. "
          "Le panneau A compte les événements disposant de positions candidates communes avant et après l’épisode. "
          "Le panneau B décrit la dispersion des médianes événementielles selon la largeur de bloc. "
          "Ces résultats restent conditionnels aux scènes retenues et aux candidats optiques; ils n’incluent pas l’incertitude de marée, de setup/runup, de géolocalisation, de classification ou de sélection des scènes. "
          "Ils ne constituent ni une validation du trait de côte ni une attribution causale.")
    (BASE/"Figure_multievent_S2_displacement_sensitivity_notes_FR.txt").write_text(note+"\n",encoding="utf-8")
    summary={"agreement_thresholds_m":support.index.tolist(),"supported_events":support.astype(int).tolist(),
             "primary_threshold_m":30,"block_widths_m":[float(w) for w in widths],
             "primary_event_count":int(primary.loc[primary.block_width_m.eq(250),"event_id"].nunique()),
             "outputs":{"png":str(png),"pdf":str(pdf),"caption_en":str(BASE/"Figure_multievent_S2_displacement_sensitivity_caption_EN.txt")}}
    (BASE/"multievent_s2_sensitivity_figure_metadata.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print("Sensitivity figure created from saved analysis table; no model was refitted.")
    print("Events with paired candidate positions by agreement threshold: "+", ".join(f"{int(x)} m={int(y)}" for x,y in zip(support.index,support.values)))
    print(f"Figure: {png} and PDF")
if __name__=="__main__":
    main()
