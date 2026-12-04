from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCENES = ROOT / "Data/Manifests/sar_optical_scene_catalog.csv"
EVENTS = ROOT / "Results/Tables/Storm_Events/storm_event_candidates_primary_P95.csv"
OUT = ROOT / "Results/Tables/Storm_Events"
WINDOWS_DAYS = (3, 7, 14, 30)
PRIMARY_WINDOW_DAYS = 7


def main() -> None:
    if not SCENES.exists() or not EVENTS.exists():
        raise SystemExit("Run Scripts/03_catalog_sar_optical_scenes.py and Scripts/08_identify_storm_events.py first.")

    scenes = pd.read_csv(SCENES, low_memory=False)
    events = pd.read_csv(EVENTS)
    scenes["time"] = pd.to_datetime(scenes["acquisition_utc"], utc=True, errors="coerce")
    scenes = scenes[scenes["time"].notna()].copy()
    for sensor in ("S1", "S2"):
        if not (scenes["sensor"] == sensor).any():
            raise SystemExit(f"No {sensor} acquisitions found in the scene inventory.")

    windows: list[dict] = []
    nearest: list[dict] = []
    priority_rows: list[dict] = []
    for _, event in events.iterrows():
        start = pd.to_datetime(event["start_utc"], utc=True)
        end = pd.to_datetime(event["end_utc"], utc=True)
        peak = pd.to_datetime(event["peak_utc"], utc=True)
        selected_by_role: dict[tuple[str, str], pd.Series | None] = {}

        for days in WINDOWS_DAYS:
            coverage: dict[str, bool] = {}
            for sensor in ("S1", "S2"):
                sg = scenes[scenes["sensor"] == sensor]
                pre = sg[(sg["time"] >= start - pd.Timedelta(days=days)) & (sg["time"] < start)]
                post = sg[(sg["time"] > end) & (sg["time"] <= end + pd.Timedelta(days=days))]
                coverage[f"{sensor}_pre"] = not pre.empty
                coverage[f"{sensor}_post"] = not post.empty

                if days == PRIMARY_WINDOW_DAYS:
                    for role, group, boundary in (("PRE", pre, start), ("POST", post, end)):
                        if group.empty:
                            selected_by_role[(sensor, role)] = None
                            continue
                        gap = (group["time"] - boundary).abs()
                        chosen = group.loc[gap.idxmin()]
                        selected_by_role[(sensor, role)] = chosen
                        cloud = pd.to_numeric(pd.Series([chosen.get("cloud_percent")]), errors="coerce").iloc[0]
                        nearest.append({
                            "event_id": event["event_id"],
                            "event_start_utc": start.isoformat(),
                            "event_end_utc": end.isoformat(),
                            "event_peak_utc": peak.isoformat(),
                            "event_peak_VHM0_m": float(event["peak_VHM0_m"]),
                            "event_threshold_m": float(event["threshold_at_peak_m"]),
                            "window_days": days,
                            "sensor": sensor,
                            "role": role,
                            "item_id": chosen["item_id"],
                            "acquisition_utc": chosen["acquisition_utc"],
                            "hours_from_event_boundary": float(gap.loc[chosen.name].total_seconds() / 3600),
                            "cloud_percent": float(cloud) if pd.notna(cloud) else np.nan,
                            "platform": chosen.get("platform", ""),
                            "orbit_state": chosen.get("orbit_state", ""),
                            "relative_orbit": chosen.get("relative_orbit", ""),
                            "sar_mode": chosen.get("sar_mode", ""),
                            "polarizations": chosen.get("polarizations", ""),
                            "assets_json": chosen["assets_json"],
                            "selected_for_download": "NO",
                            "local_scene_QA": "NOT_AVAILABLE",
                            "review_notes": "",
                        })

            complete_s1 = coverage["S1_pre"] and coverage["S1_post"]
            complete_s2 = coverage["S2_pre"] and coverage["S2_post"]
            windows.append({
                "event_id": event["event_id"],
                "event_peak_utc": peak.isoformat(),
                "event_peak_VHM0_m": float(event["peak_VHM0_m"]),
                "window_days_each_side": days,
                **{f"has_{key}_scene": value for key, value in coverage.items()},
                "S1_pre_post_supported": complete_s1,
                "S2_pre_post_supported": complete_s2,
                "both_sensors_pre_post_supported": complete_s1 and complete_s2,
            })

        primary = [r for r in windows if r["event_id"] == event["event_id"] and
                   r["window_days_each_side"] == PRIMARY_WINDOW_DAYS][0]
        s2rows = [r for r in nearest if r["event_id"] == event["event_id"] and r["sensor"] == "S2"]
        post_clouds = [r["cloud_percent"] for r in s2rows if r["role"] == "POST" and np.isfinite(r["cloud_percent"])]
        all_roles = len([r for r in nearest if r["event_id"] == event["event_id"]])
        priority_rows.append({
            "event_id": event["event_id"],
            "event_start_utc": start.isoformat(),
            "event_end_utc": end.isoformat(),
            "event_peak_utc": peak.isoformat(),
            "season": event.get("season", ""),
            "seasonal_threshold_m": float(event["threshold_at_peak_m"]),
            "peak_VHM0_m": float(event["peak_VHM0_m"]),
            "excess_over_seasonal_threshold_m": float(event["peak_VHM0_m"] - event["threshold_at_peak_m"]),
            "hours_above_threshold": int(event["hours_above_threshold"]),
            "scene_roles_found_within_7d": all_roles,
            "both_sensors_bracket_within_3d": bool(next(r for r in windows if r["event_id"] == event["event_id"] and r["window_days_each_side"] == 3)["both_sensors_pre_post_supported"]),
            "both_sensors_bracket_within_7d": bool(primary["both_sensors_pre_post_supported"]),
            "both_sensors_bracket_within_14d": bool(next(r for r in windows if r["event_id"] == event["event_id"] and r["window_days_each_side"] == 14)["both_sensors_pre_post_supported"]),
            "both_sensors_bracket_within_30d": bool(next(r for r in windows if r["event_id"] == event["event_id"] and r["window_days_each_side"] == 30)["both_sensors_pre_post_supported"]),
            "median_nearest_S2_post_tile_cloud_percent": float(np.median(post_clouds)) if post_clouds else np.nan,
            "priority_status": "CATALOGUE_PRIORITY_ONLY",
            "selected_for_download": "NO",
            "review_notes": "",
        })

    OUT.mkdir(parents=True, exist_ok=True)
    window_frame = pd.DataFrame(windows)
    nearest_frame = pd.DataFrame(nearest)
    priority = pd.DataFrame(priority_rows)
    window_frame.to_csv(OUT / "storm_event_sensor_support_by_window.csv", index=False, encoding="utf-8-sig")
    nearest_frame.to_csv(OUT / "storm_event_nearest_scenes_7d.csv", index=False, encoding="utf-8-sig")
    priority.to_csv(OUT / "storm_event_scene_priority_review.csv", index=False, encoding="utf-8-sig")

    counts = {}
    for days in WINDOWS_DAYS:
        subset = window_frame[window_frame["window_days_each_side"] == days]
        counts[f"both_sensors_pre_post_within_{days}d"] = int(subset["both_sensors_pre_post_supported"].sum())
    review = priority.sort_values(
        ["both_sensors_bracket_within_7d", "excess_over_seasonal_threshold_m", "hours_above_threshold"],
        ascending=[False, False, False],
    )
    counts["events_with_any_scene_roles_within_7d"] = int((review["scene_roles_found_within_7d"] > 0).sum())
    counts["scene_rows_in_nearest_scene_table"] = int(len(nearest_frame))
    counts["unique_nearest_scene_items"] = int(nearest_frame["item_id"].nunique())
    counts["download_selections_marked_yes"] = 0
    summary = {
        "events": int(len(events)),
        "primary_window_days_each_side": PRIMARY_WINDOW_DAYS,
        "window_days_tested": list(WINDOWS_DAYS),
        "support_counts": counts,
        "interpretation": (
            "Scene-table coverage counts catalog items only. They do not establish pixel-level quality, "
            "valid shoreline extraction, or event impact. No scene was marked for download automatically."
        ),
    }
    (OUT / "storm_event_scene_shortlist_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Storm-centered scene shortlist complete; catalogue and event inputs were read only.")
    print(f"P95 events: {len(events)}; both sensors bracket events within 7 d: {counts['both_sensors_pre_post_within_7d']}")
    print(f"Nearest 7-day scene rows: {len(nearest_frame)}; unique items: {counts['unique_nearest_scene_items']}")
    print(f"Outputs: {OUT}")
    print("selected_for_download remains NO for every row; catalogue presence is not local scene QA.")


if __name__ == "__main__":
    main()
