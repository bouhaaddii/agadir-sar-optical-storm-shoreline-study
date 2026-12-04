from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
WAVE_FILE = ROOT / "Data/Raw/Forcing/IBI_waves_Anza_hourly.nc"
AUDIT_FILE = ROOT / "Results/QC/Wave_Forcing/ibi_wave_grid_support.csv"
EVENT_FILE = ROOT / "Results/Tables/Storm_Events/storm_event_candidates_primary_P95.csv"
SUPPORT_FILE = ROOT / "Results/Tables/Storm_Events/storm_event_scene_support.csv"
OUT = ROOT / "Results/Tables/Storm_Events"
SEPARATION_HOURS = (24, 48, 72, 96, 120)


def season_name(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF"
    if month in (3, 4, 5):
        return "MAM"
    if month in (6, 7, 8):
        return "JJA"
    return "SON"


def event_sensitivity(times: pd.DatetimeIndex, values: np.ndarray, thresholds: np.ndarray,
                      node_id: str) -> list[dict]:
    valid = np.isfinite(values) & np.isfinite(thresholds)
    exceed = np.flatnonzero(valid & (values >= thresholds))
    rows: list[dict] = []
    if not len(exceed):
        return rows
    gaps_h = np.diff(times[exceed].asi8) / 3_600_000_000_000
    for separation in SEPARATION_HOURS:
        group_ids = np.r_[0, np.cumsum(gaps_h > separation)]
        durations = []
        spans = []
        peaks = []
        for group_no in np.unique(group_ids):
            positions = exceed[group_ids == group_no]
            durations.append(len(positions))
            spans.append((times[positions[-1]] - times[positions[0]]).total_seconds() / 3600)
            peaks.append(float(np.nanmax(values[positions])))
        rows.append({
            "node_id": node_id,
            "seasonal_threshold": "P95",
            "minimum_separation_hours": separation,
            "event_count": len(durations),
            "median_exceedance_hours_per_cluster": float(np.median(durations)),
            "median_first_to_last_exceedance_span_hours": float(np.median(spans)),
            "maximum_first_to_last_exceedance_span_hours": float(np.max(spans)),
            "maximum_cluster_peak_VHM0_m": float(np.max(peaks)),
        })
    return rows


def make_event_review() -> pd.DataFrame:
    events = pd.read_csv(EVENT_FILE)
    support = pd.read_csv(SUPPORT_FILE)
    support = support[support["window_days"].astype(int) == 14]
    rows: list[dict] = []
    for _, event in events.iterrows():
        item: dict = {
            "event_id": event["event_id"],
            "start_utc": event["start_utc"],
            "end_utc": event["end_utc"],
            "peak_utc": event["peak_utc"],
            "seasonal_threshold_m": event["threshold_at_peak_m"],
            "peak_VHM0_m": event["peak_VHM0_m"],
            "hours_above_threshold": event["hours_above_threshold"],
            "span_hours_first_to_last_exceedance": event["span_hours_first_to_last_exceedance"],
        }
        for sensor in ("S1", "S2"):
            matched = support[(support["event_id"] == event["event_id"]) &
                              (support["sensor"] == sensor)]
            if matched.empty:
                continue
            row = matched.iloc[0]
            prefix = sensor.lower()
            item[f"{prefix}_pre_items_14d"] = int(row["pre_event_scene_items"])
            item[f"{prefix}_post_items_14d"] = int(row["post_event_scene_items"])
            item[f"{prefix}_nearest_pre_utc"] = row["nearest_pre_scene_utc"]
            item[f"{prefix}_nearest_pre_item_id"] = row["nearest_pre_item_id"]
            item[f"{prefix}_nearest_post_utc"] = row["nearest_post_scene_utc"]
            item[f"{prefix}_nearest_post_item_id"] = row["nearest_post_item_id"]
            if sensor == "S2":
                item["s2_post_tile_cloud_median_percent"] = row["post_S2_tile_cloud_median_percent"]
        s1_full = item.get("s1_pre_items_14d", 0) > 0 and item.get("s1_post_items_14d", 0) > 0
        s2_full = item.get("s2_pre_items_14d", 0) > 0 and item.get("s2_post_items_14d", 0) > 0
        item["support_class"] = (
            "A_both_sensors_pre_and_post" if s1_full and s2_full else
            "B_one_sensor_pre_and_post" if s1_full or s2_full else
            "C_no_sensor_brackets_event"
        )
        item["review_status"] = "NOT_REVIEWED"
        item["selected_for_download"] = "NO"
        item["review_notes"] = ""
        rows.append(item)
    result = pd.DataFrame(rows)
    return result.sort_values(
        ["support_class", "peak_VHM0_m"],
        ascending=[True, False],
        key=lambda col: col.map({"A_both_sensors_pre_and_post": 0,
                                 "B_one_sensor_pre_and_post": 1,
                                 "C_no_sensor_brackets_event": 2}) if col.name == "support_class" else col,
    ).reset_index(drop=True)


def main() -> None:
    for path in (WAVE_FILE, AUDIT_FILE, EVENT_FILE, SUPPORT_FILE):
        if not path.exists():
            raise SystemExit(f"Required input is missing: {path}")
    OUT.mkdir(parents=True, exist_ok=True)
    grid = pd.read_csv(AUDIT_FILE)
    grid = grid[grid["VHM0_valid_fraction"] >= 0.90].copy()
    if grid.empty:
        raise SystemExit("No wave node meets the 90% valid-hour criterion.")
    grid = grid.sort_values("distance_from_AOI_center_km_approx").reset_index(drop=True)

    with xr.open_dataset(WAVE_FILE) as ds:
        time_name = next((name for name in ("time", "valid_time", "t") if name in ds.coords), None)
        lat_name = next((name for name in ("latitude", "lat", "y") if name in ds.coords), None)
        lon_name = next((name for name in ("longitude", "lon", "x") if name in ds.coords), None)
        if not time_name or not lat_name or not lon_name or "VHM0" not in ds:
            raise SystemExit("Could not find expected time/latitude/longitude/VHM0 data.")
        times = pd.DatetimeIndex(pd.to_datetime(ds[time_name].values, utc=True))
        hs = ds["VHM0"].transpose(time_name, lat_name, lon_name).load().to_masked_array(copy=True).filled(np.nan)
        lats = np.asarray(ds[lat_name].values, dtype=float)
        lons = np.asarray(ds[lon_name].values, dtype=float)
        p95 = []
        for node_index, node in grid.iterrows():
            iy = int(np.argmin(np.abs(lats - float(node["latitude"]))))
            ix = int(np.argmin(np.abs(lons - float(node["longitude"]))))
            values = np.asarray(hs[:, iy, ix], dtype=float)
            frame = pd.DataFrame({"time": times, "VHM0": values}).dropna()
            seasons = frame["time"].dt.month.map(season_name)
            threshold_by_season = frame.groupby(seasons)["VHM0"].quantile(0.95)
            threshold_series = seasons.map(threshold_by_season).to_numpy(dtype=float)
            p95.extend(event_sensitivity(
                pd.DatetimeIndex(frame["time"]), frame["VHM0"].to_numpy(dtype=float),
                threshold_series, f"node_{node_index + 1}"
            ))

    sensitivity = pd.DataFrame(p95)
    sensitivity.to_csv(OUT / "storm_event_separation_sensitivity.csv", index=False, encoding="utf-8-sig")
    review = make_event_review()
    review.to_csv(OUT / "storm_event_review_template.csv", index=False, encoding="utf-8-sig")

    primary = review
    summary = {
        "event_count_primary_P95": int(len(primary)),
        "support_window_days": 14,
        "support_counts": primary["support_class"].value_counts().to_dict(),
        "selected_for_download_count": 0,
        "separation_sensitivity_hours": list(SEPARATION_HOURS),
        "event_sensitivity": sensitivity.to_dict(orient="records"),
        "interpretation": (
            "Scene counts are catalogue availability only. Tile cloud percentages do not replace local QA. "
            "No event or scene is automatically accepted, and no erosion, recovery, or sediment flux is inferred."
        ),
    }
    (OUT / "storm_event_observation_support_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    notes = (
        "Revue des événements P95 — Anza\n\n"
        "Le fichier storm_event_review_template.csv contient une ligne par événement candidat. "
        "La classe A signale au moins une scène Sentinel-1 et Sentinel-2 avant ET après l'événement "
        "dans une fenêtre de 14 jours. La classe B indique qu'un seul capteur encadre l'événement; "
        "la classe C indique qu'aucun capteur ne le fait.\n\n"
        "Ces classes décrivent seulement la disponibilité du catalogue. Elles ne valident ni les "
        "waterlines ni l'impact morphologique. L'imagerie Sentinel-2 exige un contrôle nuage/pixel; "
        "les observations radar exigent le contrôle de géométrie et de marée. Toutes les lignes restent "
        "NOT_REVIEWED et selected_for_download=NO jusqu'à la revue des quicklooks et de la couverture locale.\n\n"
        "La table storm_event_separation_sensitivity.csv recalcule le nombre et la durée apparente des "
        "clusters P95 pour des séparations de 24, 48, 72, 96 et 120 h. Elle évalue la dépendance à la "
        "règle de regroupement; elle ne constitue pas une validation indépendante du forçage IBI.\n"
    )
    (OUT / "storm_event_review_notes_FR.txt").write_text(notes, encoding="utf-8")

    print("Event-window review and separation sensitivity complete; input rasters, NetCDF and scene catalog were read only.")
    print(f"P95 events: {len(review)}; 14-day support classes: {summary['support_counts']}")
    print(f"Outputs: {OUT}")
    print("No event was accepted and no scene was automatically selected for download.")


if __name__ == "__main__":
    main()
