from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "Results/Tables/Storm_Events/storm_event_candidates_primary_P95.csv"
CATALOGUE = ROOT / "Data/Manifests/s2_multievent_6h_3d_download_selection.csv"
REVIEW = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/accepted_multievent_s2_event_role_assignments.csv"
PREPOST = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/s2_event_pre_post_candidate_displacement_summary.csv"
OUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_Support_Selection_Audit"

STAGES = [
    ("All P95 events", "all"),
    ("Catalogue pre/post scenes", "catalogue"),
    ("Visually retained pre/post", "visual"),
    ("Consensus positions paired", "consensus"),
]
SEASON_ORDER = ["DJF", "MAM", "JJA", "SON"]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    events = pd.read_csv(EVENTS)
    catalogue = pd.read_csv(CATALOGUE)
    review = pd.read_csv(REVIEW)
    prepost = pd.read_csv(PREPOST)

    if events.event_id.duplicated().any():
        raise ValueError("The P95 event table must contain one row per event_id.")

    catalogue_ids = set(catalogue.event_id.dropna().astype(str))
    role_sets = review.groupby("event_id").role.agg(
        lambda values: set(values.dropna().astype(str).str.lower())
    )
    visual_ids = set(role_sets[role_sets.map(lambda value: {"pre", "post"}.issubset(value))].index.astype(str))
    paired_ids = set(
        prepost.loc[prepost.status.eq("PAIRED_CANDIDATE_POSITIONS"), "event_id"].dropna().astype(str)
    )

    ids = set(events.event_id.astype(str))
    stages = {
        "all": ids,
        "catalogue": catalogue_ids,
        "visual": visual_ids,
        "consensus": paired_ids,
    }
    outside = {name: sorted(value - ids) for name, value in stages.items() if name != "all"}
    if any(outside.values()):
        raise ValueError(f"Stage event IDs absent from the P95 event inventory: {outside}")

    events["event_id"] = events.event_id.astype(str)
    events["event_start"] = pd.to_datetime(events.start_utc, utc=True, errors="coerce")
    events["year"] = events.event_start.dt.year
    events["month"] = events.event_start.dt.month
    def season(month):
        if pd.isna(month):
            return None
        if month in (12, 1, 2):
            return "DJF"
        if month in (3, 4, 5):
            return "MAM"
        if month in (6, 7, 8):
            return "JJA"
        return "SON"

    events["season"] = events.month.map(season)

    for _, key in STAGES:
        events[f"stage_{key}"] = events.event_id.isin(stages[key])

    summary_rows = []
    season_rows = []
    year_rows = []
    for label, key in STAGES:
        group = events.loc[events[f"stage_{key}"]].copy()
        count = len(group)
        summary_rows.append({
            "stage": label,
            "events": count,
            "percent_of_all_P95_events": 100 * count / max(len(events), 1),
            "years_represented": int(group.year.nunique()),
            "median_peak_VHM0_m": float(group.peak_VHM0_m.median()),
            "mean_peak_VHM0_m": float(group.peak_VHM0_m.mean()),
            "median_hours_above_threshold": float(group.hours_above_threshold.median()),
            "median_peak_excess_m": float(group.peak_excess_over_threshold_m.median()),
            "median_integrated_excess_m_hour": float(group.sum_hourly_excess_VHM0_m_hour.median()),
        })
        for season in SEASON_ORDER:
            n = int(group.season.eq(season).sum())
            season_rows.append({
                "stage": label,
                "season": season,
                "events": n,
                "percent_within_stage": 100 * n / max(count, 1),
            })
        for year, n in group.groupby("year", dropna=True).size().items():
            year_rows.append({"stage": label, "year": int(year), "events": int(n)})

    summary = pd.DataFrame(summary_rows)
    season_table = pd.DataFrame(season_rows)
    year_table = pd.DataFrame(year_rows)
    membership = events[[
        "event_id", "start_utc", "peak_utc", "peak_VHM0_m",
        "hours_above_threshold", "span_hours_first_to_last_exceedance",
        "peak_excess_over_threshold_m", "sum_hourly_excess_VHM0_m_hour",
        "season", "year", "stage_catalogue", "stage_visual", "stage_consensus",
    ]].copy()
    membership["final_support_stage"] = np.select(
        [membership.stage_consensus, membership.stage_visual, membership.stage_catalogue],
        ["consensus positions", "visually retained pair", "catalogue pair"],
        default="not catalogue paired",
    )

    summary_path = OUT / "multievent_support_attrition_summary.csv"
    season_path = OUT / "multievent_support_attrition_by_season.csv"
    year_path = OUT / "multievent_support_attrition_by_year.csv"
    membership_path = OUT / "multievent_support_attrition_event_membership.csv"
    summary.to_csv(summary_path, index=False)
    season_table.to_csv(season_path, index=False)
    year_table.to_csv(year_path, index=False)
    membership.to_csv(membership_path, index=False)

    fig, axes = plt.subplots(1, 3, figsize=(15, 5.2), constrained_layout=True)
    colors = ["#34495e", "#4c78a8", "#f2a541", "#2a9d8f"]
    labels = [item[0] for item in STAGES]
    counts = [len(stages[key]) for _, key in STAGES]
    x = np.arange(len(labels))
    bars = axes[0].bar(x, counts, color=colors, edgecolor="white", linewidth=0.8)
    axes[0].set_xticks(x, ["All P95\nevents", "Catalogue\npairs", "Visually retained\npairs", "Consensus\npairs"])
    axes[0].set_ylabel("Number of events")
    axes[0].set_title("A  Observation-support attrition", loc="left", fontweight="bold")
    axes[0].set_ylim(0, max(counts) * 1.18)
    for bar, count in zip(bars, counts):
        axes[0].text(bar.get_x() + bar.get_width()/2, count + max(counts)*0.025,
                     f"{count}\n({100*count/max(len(events),1):.1f}%)",
                     ha="center", va="bottom", fontsize=9)

    bottom = np.zeros(len(labels))
    season_colors = {"DJF": "#4c78a8", "MAM": "#72b7b2", "JJA": "#f2cf5b", "SON": "#f58518"}
    for season in SEASON_ORDER:
        values = []
        for _, key in STAGES:
            n = int(events.loc[events[f"stage_{key}"], "season"].eq(season).sum())
            values.append(100 * n / max(len(stages[key]), 1))
        axes[1].bar(x, values, bottom=bottom, color=season_colors[season], label=season, width=0.7)
        bottom += np.asarray(values)
    axes[1].set_xticks(x, ["All P95\nevents", "Catalogue\npairs", "Visually retained\npairs", "Consensus\npairs"])
    axes[1].set_ylim(0, 125)
    axes[1].set_ylabel("Events within stage (%)")
    axes[1].set_title("B  Seasonal composition", loc="left", fontweight="bold")
    axes[1].legend(title="Season", frameon=False, ncol=4, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, 0.99))

    peak_groups = [events.loc[events[f"stage_{key}"], "peak_VHM0_m"].dropna().to_numpy() for _, key in STAGES]
    box = axes[2].boxplot(peak_groups, patch_artist=True, showfliers=False, widths=0.58)
    for patch, color in zip(box["boxes"], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.78)
    rng = np.random.default_rng(4512)
    for index, values in enumerate(peak_groups, start=1):
        axes[2].scatter(index + rng.uniform(-0.10, 0.10, len(values)), values,
                        s=11, alpha=0.28, color=colors[index-1], edgecolors="none")
    axes[2].set_xticks(x + 1, ["All P95", "Catalogue", "Visual pair", "Consensus"])
    axes[2].set_ylabel("Event peak significant wave height, VHM0 (m)")
    axes[2].set_title("C  Event-intensity distribution", loc="left", fontweight="bold")
    axes[2].grid(axis="y", color="#d9dfe3", linewidth=0.7)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=8)

    fig.suptitle("Storm-event observation support and selection", fontsize=15, fontweight="bold")
    png = OUT / "Figure_multievent_support_attrition.png"
    pdf = OUT / "Figure_multievent_support_attrition.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    caption = (
        "Figure. Attrition from the full P95 wave-event inventory to the optically supported event sample. "
        "Panel A reports event counts and percentages of all inventoried P95 events at each stage: the predefined cohort filter (minimum event duration and pre/post catalogue-scene availability), "
        "visually retained pre/post scene pairs, and paired positions from the 30 m inter-method consensus. "
        "Panel B shows the seasonal composition within each stage; panel C compares event peak significant wave height (VHM0). "
        "Stages are nested selection subsets. The distributions describe observation support and are not tests of storm impact or causal inference."
    )
    (OUT / "Figure_multievent_support_attrition_caption_EN.txt").write_text(caption + "\n", encoding="utf-8")
    stage_sets = [stages[key] for _, key in STAGES]
    nested = all(stage_sets[i + 1].issubset(stage_sets[i]) for i in range(len(stage_sets) - 1))
    metadata = {
        "full_P95_events": len(ids),
        "catalogue_pre_post_events": len(catalogue_ids),
        "visually_retained_pre_post_events": len(visual_ids),
        "consensus_position_pairs": len(paired_ids),
        "stages_are_nested": bool(nested),
        "input_peak_intensity_variable": "peak_VHM0_m",
        "inference": "Descriptive selection-support audit; no hypothesis test or causal estimate.",
        "outputs": {
            "summary": str(summary_path), "season": str(season_path),
            "year": str(year_path), "membership": str(membership_path),
            "figure_png": str(png), "figure_pdf": str(pdf),
        },
    }
    (OUT / "multievent_support_attrition_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    notes = (
        "Audit de l'attrition du support optique des événements P95.\n"
        "Les étapes comptent l'inventaire P95, le filtre de cohorte (durée minimale de 6 h et scènes pré/post), "
        "les paires visuellement retenues, puis les paires ayant des positions consensus.\n"
        "Les distributions décrivent le mécanisme de sélection de l'échantillon; elles ne constituent "
        "ni un test de différence d'impact, ni une validation de ligne de côte.\n"
        "Les associations et les comparaisons de déplacement restent conditionnelles aux événements "
        "pour lesquels les observations optiques ont un support exploitable.\n"
    )
    (OUT / "interpretation_notes_FR.txt").write_text(notes, encoding="utf-8")

    print("Multi-event support-selection audit complete; source scenes and forcing were read only.")
    print(f"Stages: {len(ids)} P95 events -> {len(catalogue_ids)} catalogue pairs -> {len(visual_ids)} visually retained pairs -> {len(paired_ids)} consensus pairs")
    print(f"Stages nested: {nested}; median peak VHM0 by stage: " +
          ", ".join(f"{row.stage}={row.median_peak_VHM0_m:.2f} m" for row in summary.itertuples()))
    print(f"Outputs: {OUT}")
    print("This is a descriptive observation-selection audit, not a storm-impact test.")


if __name__ == "__main__":
    main()
