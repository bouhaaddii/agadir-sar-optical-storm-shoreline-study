from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change"
CTX=BASE/"Hydrodynamic_Context"
INPUT=CTX/"multievent_s2_displacement_wave_ssh_context.csv"
REPLICATES=5000
SEED=20261204

def rho(x,y):
    x=np.asarray(x,dtype=float); y=np.asarray(y,dtype=float)
    ok=np.isfinite(x)&np.isfinite(y)
    if ok.sum()<5 or np.unique(x[ok]).size<2 or np.unique(y[ok]).size<2:
        return np.nan
    return float(spearmanr(x[ok],y[ok]).statistic)

def main():
    if not INPUT.exists():
        raise SystemExit(f"Missing event-level context table: {INPUT}")
    d=pd.read_csv(INPUT,low_memory=False)
    shift=pd.to_numeric(d["median_of_250m_block_medians_m"],errors="coerce").to_numpy()
    variables=[
        ("IBI SSH nearest wet cell","post_minus_pre_zos_period_anomaly_m"),
        ("IBI SSH second wet cell","post_minus_pre_zos_node2_anomaly_m"),
        ("IBI SSH third wet cell","post_minus_pre_zos_node3_anomaly_m"),
        ("IBI Hs nearest node","post_minus_pre_VHM0_m"),
        ("IBI Hs second node","post_minus_pre_VHM0_node2_m"),
    ]
    rng=np.random.default_rng(SEED)
    out=[]
    for label,col in variables:
        x=pd.to_numeric(d[col],errors="coerce").to_numpy()
        ok=np.isfinite(x)&np.isfinite(shift)
        xx,yy=x[ok],shift[ok]
        observed=rho(xx,yy)
        loo=np.array([rho(np.delete(xx,i),np.delete(yy,i)) for i in range(len(xx))])
        boot=[]
        if np.isfinite(observed):
            n=len(xx)
            for _ in range(REPLICATES):
                idx=rng.integers(0,n,n)
                val=rho(xx[idx],yy[idx])
                if np.isfinite(val):
                    boot.append(val)
        out.append({
            "context":label,"variable":col,"n_events":len(xx),"spearman_rho":observed,
            "leave_one_event_out_min_rho":float(np.nanmin(loo)) if np.isfinite(loo).any() else np.nan,
            "leave_one_event_out_max_rho":float(np.nanmax(loo)) if np.isfinite(loo).any() else np.nan,
            "event_bootstrap_replicates_requested":REPLICATES,"event_bootstrap_valid_replicates":len(boot),
            "event_bootstrap_95pct_low":float(np.quantile(boot,.025)) if boot else np.nan,
            "event_bootstrap_95pct_high":float(np.quantile(boot,.975)) if boot else np.nan,
            "interpretation":"descriptive robustness interval conditional on selected events and regional model; not a p-value or causal estimate"
        })
    result=pd.DataFrame(out)
    path=CTX/"multievent_s2_forcing_association_robustness.csv"
    result.to_csv(path,index=False,encoding="utf-8-sig")

    ids=pd.concat([d.pre_supported_scene.astype(str),d.post_supported_scene.astype(str)],ignore_index=True)
    counts=ids.value_counts()
    primary=result.iloc[0]
    ssh_corr=[float(result.iloc[i].spearman_rho) for i in (0,1,2)]
    wave_corr=[float(result.iloc[i].spearman_rho) for i in (3,4)]
    fig,ax=plt.subplots(figsize=(8.3,4.8),constrained_layout=True)
    boot=[]
    x=pd.to_numeric(d["post_minus_pre_zos_period_anomaly_m"],errors="coerce").to_numpy()
    ok=np.isfinite(x)&np.isfinite(shift); x=x[ok]; y=shift[ok]
    for _ in range(REPLICATES):
        ix=rng.integers(0,len(x),len(x))
        v=rho(x[ix],y[ix])
        if np.isfinite(v): boot.append(v)
    ax.hist(boot,bins=35,color="#74a9cf",edgecolor="white",alpha=.92)
    ax.axvline(primary.spearman_rho,color="#d95f0e",lw=2,label=f"Observed ρ = {primary.spearman_rho:.2f}")
    ax.axvline(primary.event_bootstrap_95pct_low,color="#333333",lw=1.2,ls="--",label="Conditional 95% event-bootstrap interval")
    ax.axvline(primary.event_bootstrap_95pct_high,color="#333333",lw=1.2,ls="--")
    ax.set_xlabel("Spearman rank correlation (event bootstrap)")
    ax.set_ylabel("Resampled event count")
    ax.set_title("Robustness of candidate displacement–IBI SSH association")
    ax.legend(frameon=False,fontsize=8)
    ax.grid(axis="y",alpha=.2)
    png=CTX/"Figure_multievent_S2_SSH_association_bootstrap.png"
    pdf=CTX/"Figure_multievent_S2_SSH_association_bootstrap.pdf"
    fig.savefig(png,dpi=240,bbox_inches="tight"); fig.savefig(pdf,bbox_inches="tight"); plt.close(fig)
    caption=("Figure. Event-level bootstrap distribution of the Spearman association between pre/post candidate-waterline displacement and the change in relative IBI sea-surface-height anomaly at the nearest wet model cell. "
             "The orange line is the observed rank correlation and dashed lines show the 2.5th and 97.5th percentiles from 5,000 resamples of the 33 selected event pairs. "
             "The interval is conditional on this event sample, scene-selection rule, candidate extraction, and regional product; it is not a significance test, tide-gauge validation, vertical-datum tie, or causal correction.")
    (CTX/"Figure_multievent_S2_SSH_association_bootstrap_caption_EN.txt").write_text(caption+"\n",encoding="utf-8")
    summary={
        "paired_events":int(len(d)),"unique_pre_post_scene_products":int(ids.nunique()),
        "scene_products_reused_across_pairs":int((counts>1).sum()),
        "primary_ssh_spearman_rho":float(primary.spearman_rho),
        "ssh_rho_across_three_supported_cells":ssh_corr,
        "wave_height_rho_across_two_nearest_nodes":wave_corr,
        "bootstrap_replicates":REPLICATES,"bootstrap_seed":SEED,
        "conditional_95pct_event_bootstrap_interval":[float(primary.event_bootstrap_95pct_low),float(primary.event_bootstrap_95pct_high)],
        "limitations":["Event bootstrap does not propagate model, shoreline extraction, water-level, runup, geolocation, datum, or selection uncertainty.",
                       "Regional IBI SSH is not a local gauge; correlation cannot distinguish morphology from water-level expression in optical waterlines.",
                       "No positional correction or causal model is fitted."],
        "outputs":{"robustness_table":str(path),"figure_png":str(png),"figure_pdf":str(pdf)}
    }
    (CTX/"multievent_ssh_association_robustness_metadata.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print("Event-level SSH association robustness audit complete; source data and previous estimates were read only.")
    print(f"Paired events: {len(d)}; unique selected scenes: {ids.nunique()}; shared scene products: {summary['scene_products_reused_across_pairs']}")
    print(f"Nearest-cell SSH association: rho={primary.spearman_rho:.3f}; leave-one-event-out range {primary.leave_one_event_out_min_rho:.3f} to {primary.leave_one_event_out_max_rho:.3f}")
    print(f"Conditional event-bootstrap 95% interval: {primary.event_bootstrap_95pct_low:.3f} to {primary.event_bootstrap_95pct_high:.3f}")
    print(f"SSH rho across 3 cells: {', '.join(f'{v:.3f}' for v in ssh_corr)}; Hs rho across 2 nodes: {', '.join(f'{v:.3f}' for v in wave_corr)}")
    print(f"Table: {path}")
    print(f"Figure: {png} and PDF")
    print("This robustness interval is descriptive and cannot validate or correct shoreline candidates.")
if __name__=="__main__":main()
