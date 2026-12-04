from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PRIORITY_FILE = ROOT / "Results/Tables/Storm_Events/storm_event_scene_priority_review.csv"
NEAREST_FILE = ROOT / "Results/Tables/Storm_Events/storm_event_nearest_scenes_7d.csv"
OUT = ROOT / "Results/Tables/Storm_Events"


def main() -> None:
    if not PRIORITY_FILE.exists() or not NEAREST_FILE.exists():
        raise SystemExit("Run Scripts/10_build_storm_scene_shortlist.py first.")
    events = pd.read_csv(PRIORITY_FILE)
    scenes = pd.read_csv(NEAREST_FILE, low_memory=False)
    events["event_peak_utc"] = pd.to_datetime(events["event_peak_utc"], utc=True)
    events["event_year"] = events["event_peak_utc"].dt.year
    events = events[events["both_sensors_bracket_within_7d"].astype(str).str.lower().eq("true")].copy()
    if events.empty:
        raise SystemExit("No event has both sensors before and after within the 7-day window.")

    # A process-development pilot only: one objectively strongest seasonal-threshold exceedance
    # per year, prioritizing the peak excess and then the duration above threshold.
    pilot = (
        events.sort_values(
            ["event_year", "excess_over_seasonal_threshold_m", "hours_above_threshold", "event_peak_utc"],
            ascending=[True, False, False, True],
        )
        .groupby("event_year", as_index=False, sort=True)
        .head(1)
        .sort_values("event_year")
        .copy()
    )
    pilot["pilot_purpose"] = "processing_and_QA_workflow_only"
    pilot["final_inference_sample"] = "NO"
    pilot["selected_for_download"] = "YES"
    pilot.to_csv(OUT / "storm_event_pilot_one_per_year.csv", index=False, encoding="utf-8-sig")

    pilot_ids = set(pilot["event_id"].astype(str))
    pilot_scenes = scenes[scenes["event_id"].astype(str).isin(pilot_ids)].copy()
    if pilot_scenes.empty:
        raise SystemExit("The pilot events have no nearest scenes in the scene-candidate table.")
    pilot_scenes["event_year"] = pd.to_datetime(pilot_scenes["event_peak_utc"], utc=True).dt.year
    merged: list[dict] = []
    for item_id, group in pilot_scenes.groupby("item_id", sort=False):
        first = group.iloc[0].to_dict()
        first["event_ids"] = ";".join(sorted(group["event_id"].astype(str).unique()))
        first["roles"] = ";".join(sorted(set(f"{r.event_id}:{r.sensor}_{r.role}" for r in group.itertuples())))
        first["role_count"] = int(group[["event_id", "sensor", "role"]].drop_duplicates().shape[0])
        first["selected_for_download"] = "YES"
        first["local_scene_QA"] = "NOT_AVAILABLE"
        first["review_notes"] = ""
        merged.append(first)
    scene_selection = pd.DataFrame(merged).sort_values(
        ["event_year", "acquisition_utc", "sensor", "item_id"]
    )
    scene_selection.to_csv(OUT / "storm_event_pilot_scene_selection.csv", index=False, encoding="utf-8-sig")

    summary = {
        "selection_rule": (
            "Among events with both S1 and S2 catalogue scenes before and after within 7 days, "
            "choose one event per year with the greatest peak excess over its season-specific P95; "
            "break ties by hours above threshold."
        ),
        "purpose": "Technical workflow and QA pilot only; not a final event sample or inferential design.",
        "pilot_events": int(len(pilot)),
        "years": pilot["event_year"].astype(int).tolist(),
        "unique_scene_items": int(scene_selection["item_id"].nunique()),
        "selection_marked_yes": int(len(scene_selection)),
        "caveat": (
            "The pilot rule intentionally favors high exceedances and is unsuitable for estimating an unbiased "
            "storm-response distribution. Check local image quality, orbit compatibility, and within-scene QA."
        ),
    }
    (OUT / "storm_event_pilot_selection_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Annual storm-event pilot shortlist prepared; all inputs were read only.")
    print(f"Pilot events: {len(pilot)} across {len(summary['years'])} years; unique scenes: {summary['unique_scene_items']}")
    print(f"Selection table: {OUT / 'storm_event_pilot_scene_selection.csv'}")
    print("Pilot scenes are marked YES for technical QA download only; this is not visual acceptance or a final inference sample.")


if __name__ == "__main__":
    main()
