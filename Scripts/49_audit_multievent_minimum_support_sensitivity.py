"""Audit how minimum paired shoreline support affects event-level associations.

This is a sensitivity diagnostic only. It does not change the primary event
selection, waterlines, or reported estimates.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/multievent_s2_displacement_wave_ssh_context.csv"
VISUAL_REVIEW = ROOT / "Results/QC/MultiEvent_PrePost_Visual_Review/pre_post_scene_visual_review.csv"
OUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/Minimum_Support_Sensitivity"
SUPPORT_THRESHOLDS_M = (0, 250, 500, 1000, 2000, 3000)
SEED = 20261204


def finite_pair(frame: pd.DataFrame, x: str, y: str) -> pd.DataFrame:
    valid = np.isfinite(pd.to_numeric(frame[x], errors="coerce")) & np.isfinite(
        pd.to_numeric(frame[y], errors="coerce")
    )
    return frame.loc[valid].copy()


def bootstrap_rho(frame: pd.DataFrame, x: str, y: str, reps: int, rng: np.random.Generator) -> tuple[float, float]:
    n = len(frame)
    if n < 5:
        return float("nan"), float("nan")
    xv = frame[x].to_numpy(dtype=float)
    yv = frame[y].to_numpy(dtype=float)
    estimates = np.empty(reps, dtype=float)
    for b in range(reps):
        ix = rng.integers(0, n, size=n)
        if np.ptp(xv[ix]) == 0 or np.ptp(yv[ix]) == 0:
            estimates[b] = np.nan
        else:
            estimates[b] = spearmanr(xv[ix], yv[ix]).statistic
    estimates = estimates[np.isfinite(estimates)]
    if not len(estimates):
        return float("nan"), float("nan")
    return tuple(float(v) for v in np.quantile(estimates, [0.025, 0.975]))


def association_row(frame: pd.DataFrame, support_min: int, x: str, label: str, reps: int,
                    rng: np.random.Generator) -> dict:
    subset = finite_pair(frame.loc[frame["paired_alongshore_length_m"] >= support_min], x,
                         "median_of_250m_block_medians_m")
    rho = float(spearmanr(subset[x], subset["median_of_250m_block_medians_m"]).statistic) if len(subset) >= 3 else float("nan")
    lo, hi = bootstrap_rho(subset, x, "median_of_250m_block_medians_m", reps, rng)
    loo = []
    if len(subset) >= 4:
        for i in range(len(subset)):
            held = subset.drop(subset.index[i])
            val = spearmanr(held[x], held["median_of_250m_block_medians_m"]).statistic
            if np.isfinite(val):
                loo.append(float(val))
    return {
        "minimum_common_support_m": support_min,
        "association": label,
        "n_events": int(len(subset)),
        "spearman_rho": rho,
        "event_bootstrap_95pct_low": lo,
        "event_bootstrap_95pct_high": hi,
        "leave_one_event_out_min": min(loo) if loo else float("nan"),
        "leave_one_event_out_max": max(loo) if loo else float("nan"),
        "bootstrap_replicates_requested": reps,
        "bootstrap_seed": SEED,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--replicates", type=int, default=5000)
    args = parser.parse_args()
    if args.replicates < 100:
        raise SystemExit("Use at least 100 bootstrap replicates for this diagnostic.")
    OUT.mkdir(parents=True, exist_ok=True)
    data = pd.read_csv(INPUT)
    numeric = ["paired_alongshore_length_m", "alongshore_blocks", "paired_rows",
               "median_of_250m_block_medians_m", "post_minus_pre_zos_period_anomaly_m",
               "post_minus_pre_VHM0_m"]
    for col in numeric:
        data[col] = pd.to_numeric(data[col], errors="coerce")

    review = pd.read_csv(VISUAL_REVIEW)
    flagged = review.loc[review["assistant_screening"] == "FLAG_FOR_CLOSE_REVIEW"]
    flags = flagged.groupby("event_id").apply(
        lambda f: "; ".join(f"{r.role}: {r.notes}" for r in f.itertuples()),
        include_groups=False,
    )
    data["visual_review_flag"] = data["event_id"].map(flags).fillna("")
    data["minimum_support_flag_lt_1000m"] = data["paired_alongshore_length_m"] < 1000
    data["minimum_support_flag_lt_4_blocks"] = data["alongshore_blocks"] < 4
    data.to_csv(OUT / "multievent_support_and_visual_flags.csv", index=False)

    rng = np.random.default_rng(SEED)
    rows = []
    for threshold in SUPPORT_THRESHOLDS_M:
        rows.append(association_row(data, threshold, "post_minus_pre_zos_period_anomaly_m",
                                     "candidate shift vs IBI SSH anomaly", args.replicates, rng))
        rows.append(association_row(data, threshold, "post_minus_pre_VHM0_m",
                                     "candidate shift vs delta VHM0", args.replicates, rng))
    results = pd.DataFrame(rows)
    results.to_csv(OUT / "association_by_minimum_common_support.csv", index=False)

    summary = {
        "input": str(INPUT),
        "visual_review_input": str(VISUAL_REVIEW),
        "events_in_primary_context_table": int(len(data)),
        "events_with_any_visual_flag": int(data["visual_review_flag"].ne("").sum()),
        "events_below_1000m_common_support": int(data["minimum_support_flag_lt_1000m"].sum()),
        "events_below_four_250m_blocks": int(data["minimum_support_flag_lt_4_blocks"].sum()),
        "thresholds_m": list(SUPPORT_THRESHOLDS_M),
        "replicates_per_estimate": args.replicates,
        "seed": SEED,
        "interpretation": "Post hoc support thresholds are robustness diagnostics, not replacement primary inclusion rules. Event-level bootstrap intervals are conditional and do not include scene, waterline, datum, or forcing uncertainty.",
    }
    (OUT / "minimum_support_sensitivity_metadata.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    fig, ax = plt.subplots(figsize=(9.2, 5.6), constrained_layout=True)
    colors = {"candidate shift vs IBI SSH anomaly": "#147D92", "candidate shift vs delta VHM0": "#D17A22"}
    labels = {"candidate shift vs IBI SSH anomaly": "IBI SSH anomaly", "candidate shift vs delta VHM0": "ΔVHM0"}
    for association, group in results.groupby("association", sort=False):
        group = group.sort_values("minimum_common_support_m")
        x = group["minimum_common_support_m"].to_numpy()
        y = group["spearman_rho"].to_numpy()
        lo = group["event_bootstrap_95pct_low"].to_numpy()
        hi = group["event_bootstrap_95pct_high"].to_numpy()
        ax.plot(x, y, marker="o", linewidth=2, color=colors[association], label=labels[association])
        ax.fill_between(x, lo, hi, color=colors[association], alpha=0.16, linewidth=0)
        for xx, yy, nn in zip(x, y, group["n_events"]):
            if np.isfinite(yy):
                ax.annotate(f"n={nn}", (xx, yy), xytext=(0, 8 if association.startswith("candidate shift vs IBI") else -15),
                            textcoords="offset points", ha="center", fontsize=8, color=colors[association])
    ax.axhline(0, color="#444444", linewidth=0.8)
    ax.set_xlabel("Minimum common pre/post alongshore support (m)")
    ax.set_ylabel("Spearman rank correlation")
    ax.set_title("Association sensitivity to minimum paired shoreline support")
    ax.set_xticks(SUPPORT_THRESHOLDS_M)
    ax.grid(axis="y", color="#dddddd", linewidth=0.7)
    ax.legend(frameon=False, loc="best")
    fig.savefig(OUT / "Figure_multievent_minimum_support_sensitivity.png", dpi=300)
    fig.savefig(OUT / "Figure_multievent_minimum_support_sensitivity.pdf")
    plt.close(fig)
    (OUT / "figure_caption_EN.txt").write_text(
        "Figure. Spearman associations between paired candidate-waterline displacement and (i) regional IBI sea-surface-height anomaly and (ii) change in significant wave height, recalculated after imposing progressively larger minimum common pre/post alongshore support. Shaded bands are percentile intervals from event-row bootstrap resampling and are conditional on the selected events and products. The thresholds are post hoc robustness diagnostics; they do not redefine the primary sample or provide a physical correction or causal estimate. Labels show the number of retained events.\n",
        encoding="utf-8",
    )
    (OUT / "interpretation_notes_FR.txt").write_text(
        "Sensibilité au support spatial commun. Cette analyse recalcule les associations en exigeant successivement 0, 250, 500, 1 000, 2 000 et 3 000 m de support le long du rivage. Les seuils sont des diagnostics de robustesse définis après l'analyse principale; ils ne remplacent pas la règle primaire. L'événement E0639 (scène post-événement très nuageuse; 10 rangées et 90 m de support commun) doit être considéré comme faible support. Les intervalles bootstrap sont conditionnels aux événements retenus et aux produits utilisés; ils ne propagent pas les incertitudes de classification, de géolocalisation, de niveau d'eau local, de runup ni de sélection. Une variation de rho avec le seuil indique une dépendance au support, pas un mécanisme causal.\n",
        encoding="utf-8",
    )
    print("Minimum-support sensitivity complete; primary event selection and estimates were not changed.")
    print(f"Events: {len(data)}; visually flagged events: {summary['events_with_any_visual_flag']}; support <1 km: {summary['events_below_1000m_common_support']}")
    print(f"Table: {OUT / 'association_by_minimum_common_support.csv'}")
    print(f"Event flags: {OUT / 'multievent_support_and_visual_flags.csv'}")
    print(f"Figure: {OUT / 'Figure_multievent_minimum_support_sensitivity.png'} and PDF")
    print("Interpret thresholds as robustness checks; do not present them as a new primary filter or a shoreline correction.")


if __name__ == "__main__":
    main()
