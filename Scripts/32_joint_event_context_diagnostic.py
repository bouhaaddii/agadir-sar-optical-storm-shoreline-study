"""Join optical pre/post candidate displacement to wave and relative SSH context.

This is a descriptive matchup audit only. It does not correct candidate
waterlines, estimate a storm effect, or establish causality.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "Results/Tables/Storm_Events/S2_Optical_PrePost_Change/s2_event_pre_post_candidate_displacement_summary.csv"
WAVES = ROOT / "Results/Tables/Storm_Events/Scene_Wave_Context/event_prepost_wave_context.csv"
SSH = ROOT / "Results/Tables/Storm_Events/Scene_SeaLevel_Context/event_prepost_ibi_ssh_relative_anomalies.csv"
OUT = ROOT / "Results/Tables/Storm_Events/Joint_Event_Context"


def read(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Required prior output not found: {path}")
    return pd.read_csv(path)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    events = read(EVENTS)
    waves = read(WAVES)
    ssh = read(SSH)

    # Keep only optical rows with a candidate displacement and scene pair.
    e = events.loc[
        events["status"].eq("PAIRED_CANDIDATE_POSITIONS")
        & events["s2_pre_supported_scene"].notna()
        & events["s2_post_supported_scene"].notna()
    ].copy()
    if e["event_id"].duplicated().any():
        raise ValueError("Optical event summary has duplicate event_id rows")
    e = e.rename(columns={
        "s2_pre_supported_scene": "pre_scene",
        "s2_post_supported_scene": "post_scene",
        "s2_pre_date": "pre_date",
        "s2_post_date": "post_date",
        "median_of_250m_block_medians_m": "candidate_displacement_m",
        "block_bootstrap_95pct_low_m": "spatial_bootstrap_low_m",
        "block_bootstrap_95pct_high_m": "spatial_bootstrap_high_m",
    })
    e["sensor"] = "S2"

    keys = ["sensor", "event_id", "pre_scene", "post_scene"]
    for label, frame in (("wave", waves), ("SSH", ssh)):
        if frame.duplicated(keys).any():
            raise ValueError(f"{label} context table is not unique on exact scene-pair keys")

    keep_event = [
        "sensor", "event_id", "pre_scene", "post_scene", "pre_date", "post_date",
        "event_start_utc", "event_end_utc", "event_peak_utc", "peak_VHM0_m",
        "pre_post_scene_interval_days", "paired_rows", "paired_alongshore_length_m",
        "alongshore_blocks", "candidate_displacement_m", "spatial_bootstrap_low_m",
        "spatial_bootstrap_high_m",
    ]
    base = e[keep_event]
    wave_keep = keys + [
        "pre_VHM0", "post_VHM0", "post_minus_pre_VHM0", "pre_VTPK", "post_VTPK",
        "post_minus_pre_VTPK", "pre_VMDR", "post_VMDR", "post_minus_pre_VMDR_circular_deg",
    ]
    ssh_keep = keys + [
        "pre_period_relative_anomaly_m", "post_period_relative_anomaly_m",
        "post_minus_pre_relative_anomaly_m", "nearest_wet_cell_distance_km",
    ]
    joined = base.merge(waves[wave_keep], on=keys, how="left", validate="one_to_one", indicator="wave_join")
    joined = joined.merge(ssh[ssh_keep], on=keys, how="left", validate="one_to_one", indicator="ssh_join")
    joined["wave_context_exact_scene_pair"] = joined.pop("wave_join").eq("both")
    joined["ssh_context_exact_scene_pair"] = joined.pop("ssh_join").eq("both")

    numeric = [
        "candidate_displacement_m", "pre_post_scene_interval_days", "peak_VHM0_m",
        "post_minus_pre_VHM0", "post_minus_pre_VTPK", "post_minus_pre_VMDR_circular_deg",
        "post_minus_pre_relative_anomaly_m", "nearest_wet_cell_distance_km",
    ]
    for col in numeric:
        joined[col] = pd.to_numeric(joined[col], errors="coerce")
    joined["ssh_context_span_magnitude_m"] = joined["post_minus_pre_relative_anomaly_m"].abs()
    joined["wave_height_change_magnitude_m"] = joined["post_minus_pre_VHM0"].abs()
    joined["candidate_displacement_absolute_m"] = joined["candidate_displacement_m"].abs()

    out_csv = OUT / "s2_event_displacement_wave_ssh_context.csv"
    joined.to_csv(out_csv, index=False)

    metrics = []
    pair_specs = [
        ("candidate displacement vs modeled relative SSH change", "candidate_displacement_m", "post_minus_pre_relative_anomaly_m"),
        ("absolute candidate displacement vs absolute modeled relative SSH change", "candidate_displacement_absolute_m", "ssh_context_span_magnitude_m"),
        ("candidate displacement vs wave-height change", "candidate_displacement_m", "post_minus_pre_VHM0"),
        ("absolute candidate displacement vs absolute wave-height change", "candidate_displacement_absolute_m", "wave_height_change_magnitude_m"),
    ]
    for label, xcol, ycol in pair_specs:
        d = joined[[xcol, ycol]].dropna()
        rho = float(spearmanr(d[xcol], d[ycol]).statistic) if len(d) >= 3 else np.nan
        metrics.append({"comparison": label, "n_events": int(len(d)), "spearman_rho_descriptive": rho,
                        "p_value": "not computed", "interpretation": "exploratory association only; no causal or correction inference"})
    metrics_df = pd.DataFrame(metrics)
    metrics_csv = OUT / "s2_event_displacement_context_associations.csv"
    metrics_df.to_csv(metrics_csv, index=False)

    # An explicitly exploratory plot makes the small-n relationship visible
    # without adding a fitted trend or implying that SSH corrects the line.
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 4.7))
    panels = [
        ("post_minus_pre_relative_anomaly_m", "Modeled relative SSH change, post − pre (m)", "A  |  Relative SSH context"),
        ("post_minus_pre_VHM0", "Regional significant wave-height change, post − pre (m)", "B  |  Wave-height context"),
    ]
    for panel_index, (ax, (xcol, xlabel, title)) in enumerate(zip(axes, panels)):
        d = joined[[xcol, "candidate_displacement_m", "event_id"]].dropna()
        ax.axhline(0, color="#777777", linewidth=0.8, zorder=0)
        ax.axvline(0, color="#777777", linewidth=0.8, zorder=0)
        ax.scatter(d[xcol], d["candidate_displacement_m"], s=44, color="#2378A5",
                   edgecolor="white", linewidth=0.55, zorder=2)
        if panel_index == 0:
            for _, row in d.iterrows():
                offset = {"E0529": (4, 11), "E0664": (4, -2)}.get(row["event_id"], (4, 3))
                ax.annotate(row["event_id"], (row[xcol], row["candidate_displacement_m"]),
                            xytext=offset, textcoords="offset points", fontsize=7)
        ax.set_title(title, loc="left", fontweight="bold", fontsize=10)
        ax.set_xlabel(xlabel, fontsize=9)
        ax.tick_params(labelsize=8)
        ax.grid(True, color="#DDDDDD", linewidth=0.55, alpha=0.8)
    axes[0].set_ylabel("Optical candidate displacement (m; + eastward/landward)", fontsize=9)
    axes[1].set_ylabel("")
    fig.suptitle("Optical candidate displacement and regional forcing context (n = 11)", fontsize=12, y=0.97)
    fig.text(0.5, 0.025,
             "Descriptive event pairs only. IBI SSH is not a local gauge or datum tie; no shoreline correction or causal effect is estimated.",
             ha="center", fontsize=8)
    fig.subplots_adjust(left=0.14, right=0.98, bottom=0.22, top=0.88, wspace=0.28)
    fig_png = OUT / "Figure_s2_displacement_wave_ssh_context.png"
    fig_pdf = OUT / "Figure_s2_displacement_wave_ssh_context.pdf"
    fig.savefig(fig_png, dpi=300, bbox_inches="tight")
    fig.savefig(fig_pdf, bbox_inches="tight")
    plt.close(fig)
    caption = OUT / "figure_caption_EN.txt"
    caption.write_text(
        "Figure. Paired Sentinel-2 candidate-waterline displacement plotted against the change in regional IBI sea-surface-height anomaly (A) and significant wave height (B) between the pre- and post-event acquisitions. Each point is one of 11 event pairs; event IDs are shown in panel A, while panel B repeats the same pairs without labels for legibility. Positive displacement is eastward/landward. Displacement is a difference between extracted candidate positions, not a measured sediment response. IBI sea level is regional model context rather than a local gauge observation or vertical-datum tie. No fitted trend, shoreline correction, or causal inference is shown.\n",
        encoding="utf-8",
    )

    summary = {
        "optical_paired_events": int(len(joined)),
        "exact_wave_scene_pair_matches": int(joined["wave_context_exact_scene_pair"].sum()),
        "exact_ssh_scene_pair_matches": int(joined["ssh_context_exact_scene_pair"].sum()),
        "n_events_with_all_three_quantities": int(joined[["candidate_displacement_m", "post_minus_pre_VHM0", "post_minus_pre_relative_anomaly_m"]].dropna().shape[0]),
        "median_image_interval_days": float(joined["pre_post_scene_interval_days"].median()),
        "median_absolute_modeled_ssh_change_m": float(joined["post_minus_pre_relative_anomaly_m"].abs().median()),
        "median_absolute_wave_height_change_m": float(joined["post_minus_pre_VHM0"].abs().median()),
        "limits": [
            "Only 11 paired Sentinel-2 events are available; associations are descriptive and exploratory.",
            "IBI SSH is a regional model field, not a local gauge observation or vertical datum tie.",
            "No shoreline correction is calculated because local water-level validation and beach-face slope are unavailable.",
            "Candidate displacement is an optical waterline-position difference over multi-day image intervals, not an instantaneous storm response.",
        ],
    }
    meta = OUT / "joint_event_context_metadata.json"
    meta.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    notes = OUT / "interpretation_limits_FR.txt"
    notes.write_text(
        "Diagnostic conjoint des déplacements optiques, de la houle IBI et du SSH IBI\n\n"
        f"Paires Sentinel-2 appariées exactement par identifiants de scènes : {len(joined)}.\n"
        f"Appariements exacts avec houle : {summary['exact_wave_scene_pair_matches']}; avec SSH : {summary['exact_ssh_scene_pair_matches']}.\n"
        f"Intervalle médian entre images : {summary['median_image_interval_days']:.1f} jours.\n"
        "Les corrélations de Spearman sont descriptives et aucun p-value n’est calculé. Avec seulement onze événements, elles ne constituent pas un test confirmatoire.\n"
        "Le SSH IBI est un contexte régional modélisé, centré sur la période analysée. Ce n’est ni un marégraphe local ni un raccordement de datum.\n"
        "Aucune correction de waterline par le niveau d’eau n’est appliquée : le niveau local et la pente de plage ne sont pas validés ici.\n"
        "Les déplacements sont des différences entre positions candidates sur des images séparées de plusieurs jours; ils ne mesurent ni l’effet instantané d’une tempête, ni une récupération causale, ni un flux sédimentaire.\n",
        encoding="utf-8",
    )
    print("Joint event-context audit complete; source data and prior estimates were read only.")
    print(f"Exact scene-pair joins: wave={summary['exact_wave_scene_pair_matches']}/{len(joined)}; SSH={summary['exact_ssh_scene_pair_matches']}/{len(joined)}")
    print(f"Median image interval: {summary['median_image_interval_days']:.1f} days")
    print(f"Table: {out_csv}")
    print(f"Descriptive associations: {metrics_csv}")
    print(f"Figure: {fig_png}; {fig_pdf}")
    print(f"Figure caption (EN): {caption}")
    print(f"Metadata and limits: {meta}; {notes}")
    print("No correction, causal model, or sediment-transport estimate was produced.")


if __name__ == "__main__":
    main()
