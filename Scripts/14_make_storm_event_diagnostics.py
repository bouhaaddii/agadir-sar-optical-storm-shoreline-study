from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Results/Figures/Storm_Events"
EVENTS = ROOT / "Results/Tables/Storm_Events/storm_event_candidates_primary_P95.csv"
SENSITIVITY = ROOT / "Results/Tables/Storm_Events/storm_event_separation_sensitivity.csv"
WINDOW_SUPPORT = ROOT / "Results/Tables/Storm_Events/storm_event_sensor_support_by_window.csv"


def main() -> None:
    for path in (EVENTS, SENSITIVITY, WINDOW_SUPPORT):
        if not path.exists():
            raise SystemExit(f"Missing input: {path}. Run the storm-event pipeline first.")
    events = pd.read_csv(EVENTS)
    events["peak_time"] = pd.to_datetime(events["peak_utc"], utc=True)
    events["year"] = events["peak_time"].dt.year
    events["season"] = events["peak_time"].dt.month.map(
        lambda m: "DJF" if m in (12, 1, 2) else "MAM" if m in (3, 4, 5) else "JJA" if m in (6, 7, 8) else "SON"
    )
    sensitivity = pd.read_csv(SENSITIVITY)
    support = pd.read_csv(WINDOW_SUPPORT)
    OUT.mkdir(parents=True, exist_ok=True)

    colors = {"DJF": "#2C7FB8", "MAM": "#41AB5D", "JJA": "#F0A202", "SON": "#C44E52"}
    fig, axes = plt.subplots(2, 2, figsize=(11.6, 8.0), constrained_layout=True)
    ax = axes[0, 0]
    for season, group in events.groupby("season", sort=False):
        ax.scatter(group["peak_time"], group["peak_VHM0_m"], s=22, alpha=0.78,
                   color=colors[season], label=season, edgecolors="white", linewidths=0.25)
    ax.scatter(events["peak_time"], events["threshold_at_peak_m"], s=8, color="#343A40", alpha=0.25,
               label="Seasonal P95 at event peak")
    ax.set_title("A  Candidate wave-event peaks", loc="left", fontweight="bold")
    ax.set_ylabel("Significant wave height, VHM0 (m)")
    ax.set_xlabel("Peak time (UTC)")
    ax.grid(axis="y", color="#D9DEE5", linewidth=0.6)
    ax.legend(frameon=False, ncol=2, fontsize=8, loc="upper left")

    ax = axes[0, 1]
    annual = events.groupby("year").size()
    ax.bar(annual.index.astype(int), annual.values, color="#326273", width=0.78)
    ax.set_title("B  P95 candidate count by year", loc="left", fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("Candidate events")
    ax.set_xticks(annual.index.astype(int))
    ax.tick_params(axis="x", labelrotation=45)
    ax.grid(axis="y", color="#D9DEE5", linewidth=0.6)

    ax = axes[1, 0]
    for node, group in sensitivity.groupby("node_id"):
        group = group.sort_values("minimum_separation_hours")
        ax.plot(group["minimum_separation_hours"], group["event_count"], marker="o", linewidth=2,
                markersize=5, label=f"{node.replace('_', ' ').title()}")
    ax.set_title("C  Sensitivity to event-separation rule", loc="left", fontweight="bold")
    ax.set_xlabel("Minimum time gap used to merge exceedance clusters (h)")
    ax.set_ylabel("Candidate event clusters")
    ax.set_xticks(sorted(sensitivity["minimum_separation_hours"].unique()))
    ax.grid(color="#D9DEE5", linewidth=0.6)
    ax.legend(frameon=False, fontsize=8)

    ax = axes[1, 1]
    summary = support.groupby("window_days_each_side")["both_sensors_pre_post_supported"].agg(["sum", "count"])
    share = 100 * summary["sum"] / summary["count"]
    bars = ax.bar(summary.index.astype(int), share.values, color="#5B8E7D", width=4.3)
    ax.set_title("D  Catalogue bracketing by sensor", loc="left", fontweight="bold")
    ax.set_xlabel("Window on each side of the event (days)")
    ax.set_ylabel("Events with S1 and S2 pre/post scenes (%)")
    ax.set_xticks(summary.index.astype(int))
    ax.set_ylim(0, 110)
    ax.grid(axis="y", color="#D9DEE5", linewidth=0.6)
    for bar, n, total in zip(bars, summary["sum"], summary["count"]):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2,
                f"{int(n)}/{int(total)}", ha="center", va="bottom", fontsize=8)

    for ax in axes.flat:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.tick_params(labelsize=8)
    fig.suptitle("Regional wave-event and satellite-catalogue support diagnostics — Anza", fontsize=13, fontweight="bold")
    png = OUT / "Figure_storm_event_and_scene_support.png"
    pdf = OUT / "Figure_storm_event_and_scene_support.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    caption = (
        "Figure. Regional wave-event and satellite-catalogue support diagnostics for Anza. "
        "(A) Peak hourly significant wave height for seasonal-P95 exceedance clusters at the nearest IBI grid cell; "
        "small dark markers show the corresponding seasonal P95 threshold. (B) Number of candidate clusters by year. "
        "(C) Sensitivity of cluster counts to the minimum separation used to decluster threshold exceedances at the two "
        "eligible IBI cells. (D) Share of candidate events with at least one Sentinel-1 and Sentinel-2 catalogue item "
        "before and after the event within symmetric windows. Catalogue support is not pixel-level image quality, "
        "shoreline validation, or evidence of event-driven coastal change. IBI waves are regional model forcing."
    )
    (OUT / "figure_caption_EN.txt").write_text(caption + "\n", encoding="utf-8")
    notes = (
        "La figure décrit le seuil de houle et l'appui du catalogue, pas les réponses du rivage. "
        "La forte sensibilité du nombre de groupes à la règle de séparation doit être intégrée à la définition "
        "des événements. Les scènes cataloguées doivent encore passer le QA spatial, nuage, marée et géométrie. "
        "Ne pas présenter les comptes comme des tempêtes ayant causé une érosion observée.\n"
    )
    (OUT / "interpretation_notes_FR.txt").write_text(notes, encoding="utf-8")
    print("Storm-event diagnostic figure and captions created from saved tables.")
    print(f"PNG: {png}")
    print(f"Vector PDF: {pdf}")
    print(f"Caption and interpretation: {OUT}")


if __name__ == "__main__":
    main()
