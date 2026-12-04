from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import rankdata, spearmanr

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/multievent_s2_displacement_wave_ssh_context.csv"
OUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/Partial_Rank_Sensitivity"
Y = "median_of_250m_block_medians_m"
WAVE = "post_minus_pre_VHM0_m"
SSH = "post_minus_pre_zos_period_anomaly_m"
INTERVAL = "pre_post_scene_interval_days"
BOUNDARY = "mean_boundary_gap_hours"
MODELS = [
    ("Unadjusted", []),
    ("Adjusted for SSH anomaly", [SSH]),
    ("Adjusted for SSH + image interval", [SSH, INTERVAL]),
    ("Adjusted for SSH + image interval + event-boundary gap", [SSH, INTERVAL, BOUNDARY]),
]


def partial_rank(data: pd.DataFrame, covariates: list[str]) -> float:
    y = rankdata(data[Y].to_numpy(), method="average").astype(float)
    wave = rankdata(data[WAVE].to_numpy(), method="average").astype(float)
    if not covariates:
        return float(spearmanr(data[Y], data[WAVE]).statistic)
    columns = []
    for column in covariates:
        ranked = rankdata(data[column].to_numpy(), method="average").astype(float)
        sd = ranked.std(ddof=0)
        if sd == 0:
            return np.nan
        columns.append((ranked - ranked.mean()) / sd)
    design = np.column_stack([np.ones(len(data)), *columns])
    ry = y - design @ np.linalg.lstsq(design, y, rcond=None)[0]
    rw = wave - design @ np.linalg.lstsq(design, wave, rcond=None)[0]
    if np.std(ry) == 0 or np.std(rw) == 0:
        return np.nan
    return float(np.corrcoef(ry, rw)[0, 1])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = pd.read_csv(INPUT)
    data = data.loc[data.status.eq("PAIRED_CANDIDATE_POSITIONS")].copy()
    required = [Y, WAVE, SSH, INTERVAL, BOUNDARY]
    data = data.dropna(subset=required).reset_index(drop=True)
    if len(data) < 20:
        raise RuntimeError(f"Insufficient complete paired events for rank sensitivity: n={len(data)}")

    replicates = 5000
    rng = np.random.default_rng(4604)
    result_rows = []
    bootstrap_values: dict[str, list[float]] = {}
    for name, covariates in MODELS:
        estimate = partial_rank(data, covariates)
        draws: list[float] = []
        for _ in range(replicates):
            sampled = data.iloc[rng.integers(0, len(data), size=len(data))]
            value = partial_rank(sampled, covariates)
            if np.isfinite(value):
                draws.append(value)
        loo = []
        for index in range(len(data)):
            reduced = data.drop(index=index).reset_index(drop=True)
            value = partial_rank(reduced, covariates)
            if np.isfinite(value):
                loo.append(value)
        draws_array = np.asarray(draws, dtype=float)
        low, high = np.quantile(draws_array, [0.025, 0.975])
        bootstrap_values[name] = draws
        result_rows.append({
            "specification": name,
            "n_events": len(data),
            "covariates": "; ".join(covariates) if covariates else "none",
            "partial_rank_correlation": estimate,
            "event_bootstrap_95pct_low": float(low),
            "event_bootstrap_95pct_high": float(high),
            "bootstrap_requested": replicates,
            "bootstrap_valid": len(draws),
            "leave_one_event_out_min": float(np.min(loo)),
            "leave_one_event_out_max": float(np.max(loo)),
            "interpretation": "exploratory conditional rank association; not causal or a waterline correction",
        })

    table = pd.DataFrame(result_rows)
    csv_path = OUT / "partial_rank_wave_association_sensitivity.csv"
    table.to_csv(csv_path, index=False)

    fig, ax = plt.subplots(figsize=(10.0, 5.4), constrained_layout=True)
    y_positions = np.arange(len(table))[::-1]
    colors = ["#64748b", "#4c78a8", "#f2a541", "#2a9d8f"]
    for y_pos, row, color in zip(y_positions, table.itertuples(), colors):
        ax.plot([row.event_bootstrap_95pct_low, row.event_bootstrap_95pct_high],
                [y_pos, y_pos], color=color, linewidth=3, solid_capstyle="round")
        ax.scatter(row.partial_rank_correlation, y_pos, color=color, edgecolor="white",
                   linewidth=0.8, s=75, zorder=3)
        ax.plot([row.leave_one_event_out_min, row.leave_one_event_out_max],
                [y_pos - 0.12, y_pos - 0.12], color=color, alpha=0.35, linewidth=1.5)
    ax.axvline(0, color="#333333", linestyle="--", linewidth=1)
    ax.set_yticks(y_positions, table.specification)
    ax.set_xlim(-1.02, 1.02)
    ax.set_xlabel("Rank correlation between candidate displacement and ΔVHM0")
    ax.set_title("Partial-rank sensitivity to SSH and acquisition timing (n = 33)", loc="left", fontweight="bold")
    ax.grid(axis="x", color="#d9dfe3", linewidth=0.7)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.text(0.01, -0.17, "Dots: observed partial rank association; thick lines: event-bootstrap 95% intervals; thin lines: leave-one-event-out range.",
            transform=ax.transAxes, fontsize=8.5, va="top")
    png = OUT / "Figure_partial_rank_wave_association_sensitivity.png"
    pdf = OUT / "Figure_partial_rank_wave_association_sensitivity.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    caption = (
        "Figure. Sensitivity of the rank association between paired-event candidate-waterline displacement and change in significant wave height (ΔVHM0) "
        "to adjustment for relative IBI sea-surface-height anomaly and acquisition timing (n = 33 events). "
        "Dots show observed partial rank correlations after residualizing ranks against the listed covariates; thick intervals are percentile intervals from 5,000 event-resampling replicates; thin lines show the leave-one-event-out range. "
        "The bootstrap is conditional on the selected events and regional model. These exploratory partial associations are not a physical water-level correction, causal estimate, or independent shoreline validation."
    )
    (OUT / "Figure_partial_rank_wave_association_sensitivity_caption_EN.txt").write_text(caption + "\n", encoding="utf-8")
    notes = (
        "Sensibilité de l'association partielle de rang entre le déplacement optique candidat et ΔVHM0.\n"
        "Le calcul résidualise les rangs du déplacement et de ΔVHM0 par rapport aux rangs du SSH relatif et, dans les variantes, "
        "à l'intervalle entre acquisitions et à l'écart moyen aux limites de l'événement.\n"
        "Une association partielle différente de l'association brute indique une dépendance à la structure des covariables; "
        "elle n'identifie pas un effet hydrodynamique indépendant. L'effectif est limité à 33 événements sélectionnés et le SSH provient "
        "d'un produit régional. Les intervalles bootstrap et les plages leave-one-event-out sont conditionnels à cet échantillon.\n"
        "Ne pas interpréter ces résultats comme une correction de waterline, une preuve de causalité, une estimation de recul/accrétion, "
        "ou un flux sédimentaire.\n"
    )
    (OUT / "interpretation_notes_FR.txt").write_text(notes, encoding="utf-8")
    metadata = {
        "input": str(INPUT),
        "n_events": len(data),
        "bootstrap_replicates": replicates,
        "seed": 4604,
        "method": "Spearman-like partial rank association from correlations of residualized ranks; event-row bootstrap and leave-one-event-out sensitivity.",
        "caveat": "Exploratory conditional association only; not a causal effect, waterline correction, or independent validation.",
        "outputs": {"table": str(csv_path), "figure_png": str(png), "figure_pdf": str(pdf)},
    }
    (OUT / "partial_rank_wave_association_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("Partial-rank wave association sensitivity complete; no shoreline or hydrodynamic model was fitted.")
    print(f"Events: {len(data)}; event bootstrap replicates: {replicates} per specification.")
    for row in table.itertuples():
        print(f"  {row.specification}: partial rho={row.partial_rank_correlation:.3f}; "
              f"bootstrap interval=[{row.event_bootstrap_95pct_low:.3f}, {row.event_bootstrap_95pct_high:.3f}]")
    print(f"Outputs: {OUT}")
    print("Interpret partial associations as exploratory; no p-values or causal claims are produced.")


if __name__ == "__main__":
    main()
