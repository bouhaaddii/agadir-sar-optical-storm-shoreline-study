from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "Results/QC/Event_Scenes/S1_Corridor_Gradient_Candidates/s1_corridor_gradient_candidates_UTM29N.csv.gz"
OUT = ROOT / "Results/Tables/Storm_Events/S1_Corridor_Gradient_Sensitivity"
BOOTSTRAPS = 2000
BLOCK_WIDTH_M = 250.0
SEED = 20261202


def main() -> None:
    if not INPUT.exists():
        raise SystemExit(f"Missing candidate table: {INPUT}; run Script 27 first.")
    d = pd.read_csv(INPUT, low_memory=False)
    d["event_role"] = d.event_role.astype(str).str.upper()
    d["polarization"] = d.polarization.astype(str).str.upper()
    d["corridor_half_width_m"] = pd.to_numeric(d.corridor_half_width_m, errors="coerce")
    d["row"] = pd.to_numeric(d.row, errors="coerce").astype("Int64")
    d["northing_utm29_m"] = pd.to_numeric(d.northing_utm29_m, errors="coerce")
    d["easting_utm29_m"] = pd.to_numeric(d.easting_utm29_m, errors="coerce")
    rows: list[pd.DataFrame] = []
    summaries: list[dict[str, object]] = []
    rng = np.random.default_rng(SEED)

    for (event, pol, width), g in d.groupby(["event_id", "polarization", "corridor_half_width_m"], sort=True):
        pre = g[g.event_role.str.endswith("PRE")].copy()
        post = g[g.event_role.str.endswith("POST")].copy()
        if pre.empty or post.empty:
            continue
        # The reviewed project assigns one S1 scene to each event role.
        pre_items = pre.item_id.dropna().unique()
        post_items = post.item_id.dropna().unique()
        if len(pre_items) != 1 or len(post_items) != 1:
            summaries.append({"event_id": event, "polarization": pol, "corridor_half_width_m": int(width), "status": "AMBIGUOUS_ROLE_SCENE", "pre_scene_count": len(pre_items), "post_scene_count": len(post_items)})
            continue
        pre = pre.drop_duplicates("row").rename(columns={"easting_utm29_m": "easting_pre_m", "northing_utm29_m": "northing_pre_m", "acquisition_utc": "pre_acquisition_utc", "source_contrast": "pre_source_contrast"})
        post = post.drop_duplicates("row").rename(columns={"easting_utm29_m": "easting_post_m", "northing_utm29_m": "northing_post_m", "acquisition_utc": "post_acquisition_utc", "source_contrast": "post_source_contrast"})
        keep = ["row", "easting_pre_m", "northing_pre_m", "pre_acquisition_utc", "pre_source_contrast"]
        keep_post = ["row", "easting_post_m", "northing_post_m", "post_acquisition_utc", "post_source_contrast"]
        paired = pre[keep].merge(post[keep_post], on="row", how="inner", validate="one_to_one")
        if paired.empty:
            continue
        paired["candidate_easting_change_post_minus_pre_m"] = paired.easting_post_m - paired.easting_pre_m
        paired["northing_utm29_m"] = paired[["northing_pre_m", "northing_post_m"]].mean(axis=1)
        paired["alongshore_block_250m"] = np.floor((3371090.0 - paired.northing_utm29_m) / BLOCK_WIDTH_M).astype(int)
        paired["event_id"] = event
        paired["polarization"] = pol
        paired["corridor_half_width_m"] = int(width)
        paired["pre_item_id"] = str(pre_items[0])
        paired["post_item_id"] = str(post_items[0])
        paired["pre_date_utc"] = pd.to_datetime(paired.pre_acquisition_utc, utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        paired["post_date_utc"] = pd.to_datetime(paired.post_acquisition_utc, utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        paired["date_gap_days"] = (pd.to_datetime(paired.post_acquisition_utc, utc=True) - pd.to_datetime(paired.pre_acquisition_utc, utc=True)).dt.total_seconds() / 86400
        rows.append(paired)

        block_medians = paired.groupby("alongshore_block_250m").candidate_easting_change_post_minus_pre_m.median().to_numpy(dtype=float)
        if len(block_medians) >= 3:
            draws = np.empty(BOOTSTRAPS, dtype=float)
            for b in range(BOOTSTRAPS):
                sample = rng.choice(block_medians, size=len(block_medians), replace=True)
                draws[b] = np.median(sample)
            lo, hi = np.quantile(draws, [0.025, 0.975])
        else:
            lo = hi = np.nan
        summaries.append({
            "event_id": event,
            "polarization": pol,
            "corridor_half_width_m": int(width),
            "pre_scene": str(pre_items[0]),
            "post_scene": str(post_items[0]),
            "pre_date_utc": str(pd.to_datetime(paired.pre_acquisition_utc.iloc[0], utc=True)),
            "post_date_utc": str(pd.to_datetime(paired.post_acquisition_utc.iloc[0], utc=True)),
            "scene_gap_days": float(paired.date_gap_days.median()),
            "matched_scanlines": int(len(paired)),
            "alongshore_blocks_250m": int(paired.alongshore_block_250m.nunique()),
            "median_candidate_easting_change_m": float(paired.candidate_easting_change_post_minus_pre_m.median()),
            "equal_block_median_candidate_change_m": float(np.median(block_medians)) if len(block_medians) else np.nan,
            "block_bootstrap_95pct_low_m": float(lo),
            "block_bootstrap_95pct_high_m": float(hi),
            "bootstrap_replicates": BOOTSTRAPS,
            "status": "EXPLORATORY_CANDIDATE_SENSITIVITY_NOT_VALIDATED_CHANGE",
        })

    if not rows:
        raise SystemExit("No event has matched pre/post candidate scan lines.")
    paired_all = pd.concat(rows, ignore_index=True)
    summary = pd.DataFrame(summaries)
    OUT.mkdir(parents=True, exist_ok=True)
    pair_path = OUT / "s1_event_corridor_candidate_pre_post_by_scanline.csv.gz"
    summary_path = OUT / "s1_event_corridor_candidate_pre_post_sensitivity.csv"
    paired_all.to_csv(pair_path, index=False, compression="gzip")
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")

    fig, axes = plt.subplots(1, 2, figsize=(12, 5.5), sharey=True, constrained_layout=True)
    colors = {"VV": "#1976a3", "VH": "#d9822b"}
    for ax, pol in zip(axes, ("VV", "VH")):
        sub = summary[(summary.polarization == pol) & summary.status.astype(str).str.startswith("EXPLORATORY")]
        for _, ev in sub.groupby("event_id"):
            ev = ev.sort_values("corridor_half_width_m")
            ax.plot(ev.corridor_half_width_m, ev.equal_block_median_candidate_change_m, color="#8a8f98", lw=.8, alpha=.55, marker="o", ms=3)
        med = sub.groupby("corridor_half_width_m").equal_block_median_candidate_change_m.median().reindex([100, 200, 400, 800])
        ax.plot(med.index, med.values, color=colors[pol], lw=2.5, marker="o", ms=6, label="Median across events")
        ax.axhline(0, color="black", lw=.9, ls="--")
        ax.set_title(f"Sentinel-1 {pol}")
        ax.set_xlabel("Optical-prior search half-width (m)")
        ax.set_xticks([100, 200, 400, 800])
        ax.grid(axis="y", alpha=.22)
        ax.legend(frameon=False, loc="best")
    axes[0].set_ylabel("Candidate easting difference, post − pre (m)")
    fig.suptitle("SAR candidate displacement sensitivity to search-band width", fontsize=13, fontweight="bold")
    fig.text(.5, -.005, "Candidates are selected using an S2-derived search prior; differences are method diagnostics, not validated shoreline change or storm effects.", ha="center", fontsize=8)
    png = OUT / "Figure_S1_corridor_candidate_displacement_sensitivity.png"
    pdf = OUT / "Figure_S1_corridor_candidate_displacement_sensitivity.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)
    caption = ("Figure. Sensitivity of Sentinel-1 candidate easting differences (post minus pre) to the half-width of the search corridor around the multi-scene Sentinel-2 consensus. Thin grey lines show individual event medians; colored lines show the median across events. VV and VH are analyzed separately. The alongshore block bootstrap intervals are reported in the accompanying table. Because the S2 consensus is used to constrain candidate selection and is not independent ground truth, this figure evaluates method sensitivity only; it does not establish measured shoreline change, storm causality, or positional accuracy.")
    (OUT / "figure_caption_EN.txt").write_text(caption + "\n", encoding="utf-8")
    meta = {
        "source_candidate_rows": int(len(d)),
        "matched_event_sensitivity_rows": int(len(summary)),
        "events": sorted(summary.event_id.astype(str).unique().tolist()),
        "polarizations": ["VV", "VH"],
        "corridor_half_widths_m": [100, 200, 400, 800],
        "alongshore_block_width_m": BLOCK_WIDTH_M,
        "bootstrap_replicates": BOOTSTRAPS,
        "seed": SEED,
        "interpretation": "Exploratory sensitivity of S1 edge candidates selected within an S2-derived corridor; not validated shoreline displacement or a causal storm-response estimate.",
        "outputs": {"summary": str(summary_path), "paired_scanlines": str(pair_path), "figure_png": str(png), "figure_pdf": str(pdf)},
    }
    (OUT / "s1_corridor_candidate_sensitivity_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (OUT / "interpretation_limits_FR.txt").write_text(
        "Les déplacements calculés ici sont des différences d'abscisse est post moins pré entre candidats SAR appariés par ligne. L'extraction dépend d'un repère Sentinel-2 utilisé pour définir les bandes; elle n'est donc ni indépendante ni validée par des observations de terrain. Les résultats doivent être lus comme une sensibilité à la largeur de recherche, à la polarisation et à l'échantillonnage des blocs. Aucune correction de marée, setup/runup, angle d'incidence, vent, calibration du rétrodiffusé ou erreur de géolocalisation n'est appliquée. Ne pas qualifier les valeurs de recul/accrétion mesurés ni d'effet de tempête.\n",
        encoding="utf-8",
    )
    print("S1 event candidate displacement sensitivity complete; source scenes and candidate inputs were read only.")
    print(f"Event/polarization/corridor summaries: {len(summary)}; events: {summary.event_id.nunique()}; scanline pairs: {len(paired_all):,}")
    print(f"Summary: {summary_path}")
    print(f"Figure: {png} and PDF")
    print("Interpret the output as method sensitivity only, not validated shoreline change or storm impact.")


if __name__ == "__main__":
    main()
