from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
WAVE_FILE = ROOT / "Data/Raw/Forcing/IBI_waves_Anza_hourly.nc"
SCENE_FILE = ROOT / "Data/Manifests/sar_optical_scene_catalog.csv"
AUDIT_FILE = ROOT / "Results/QC/Wave_Forcing/ibi_wave_grid_support.csv"
OUT = ROOT / "Results/Tables/Storm_Events"
PERCENTILES = {"P90": 0.90, "P95": 0.95, "P97_5": 0.975}
MIN_SEPARATION_HOURS = 72


def season_name(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF"
    if month in (3, 4, 5):
        return "MAM"
    if month in (6, 7, 8):
        return "JJA"
    return "SON"


def distance_km(lon: float, lat: float, center_lon: float, center_lat: float) -> float:
    dx = (lon - center_lon) * 111.32 * np.cos(np.deg2rad(center_lat))
    dy = (lat - center_lat) * 111.32
    return float(np.hypot(dx, dy))


def cluster_exceedances(
    times: pd.DatetimeIndex, values: np.ndarray, thresholds: np.ndarray,
    node_id: str, percentile_name: str, min_separation_hours: int,
) -> list[dict]:
    valid = np.isfinite(values) & np.isfinite(thresholds)
    exceed = np.flatnonzero(valid & (values >= thresholds))
    if not len(exceed):
        return []

    exceed_times = times[exceed]
    gaps_h = np.diff(exceed_times.asi8) / 3_600_000_000_000
    # Exceedance clusters separated by less than 72 h are treated as one event candidate.
    group_ids = np.r_[0, np.cumsum(gaps_h > min_separation_hours)]
    events: list[dict] = []
    for group_no in np.unique(group_ids):
        positions = exceed[group_ids == group_no]
        event_values = values[positions]
        peak_local = int(np.nanargmax(event_values))
        peak_pos = int(positions[peak_local])
        start_pos, end_pos = int(positions[0]), int(positions[-1])
        excess = np.maximum(values[positions] - thresholds[positions], 0.0)
        events.append({
            "node_id": node_id,
            "threshold": percentile_name,
            "start_utc": times[start_pos].isoformat(),
            "end_utc": times[end_pos].isoformat(),
            "peak_utc": times[peak_pos].isoformat(),
            "hours_above_threshold": int(len(positions)),
            "span_hours_first_to_last_exceedance": float(
                (times[end_pos] - times[start_pos]).total_seconds() / 3600.0
            ),
            "threshold_at_peak_m": float(thresholds[peak_pos]),
            "peak_VHM0_m": float(values[peak_pos]),
            "peak_excess_over_threshold_m": float(values[peak_pos] - thresholds[peak_pos]),
            "sum_hourly_excess_VHM0_m_hour": float(excess.sum()),
            "candidate_status": "REVIEW_REQUIRED",
        })
    return events


def scene_support(events: pd.DataFrame) -> pd.DataFrame:
    if not SCENE_FILE.exists() or events.empty:
        return pd.DataFrame()
    scenes = pd.read_csv(SCENE_FILE, low_memory=False)
    scenes["time"] = pd.to_datetime(scenes["acquisition_utc"], utc=True, errors="coerce")
    rows: list[dict] = []
    primary = events[events["threshold"] == "P95"]
    for _, event in primary.iterrows():
        start = pd.Timestamp(event["start_utc"])
        end = pd.Timestamp(event["end_utc"])
        peak = pd.Timestamp(event["peak_utc"])
        for days in (7, 14, 30):
            for sensor in ("S1", "S2"):
                g = scenes[(scenes["sensor"] == sensor) & scenes["time"].notna()]
                pre = g[(g["time"] >= start - pd.Timedelta(days=days)) & (g["time"] < start)]
                post = g[(g["time"] > end) & (g["time"] <= end + pd.Timedelta(days=days))]
                nearest_pre = None
                nearest_post = None
                if not pre.empty:
                    idx = (pre["time"] - start).abs().idxmin()
                    nearest_pre = pre.loc[idx]
                if not post.empty:
                    idx = (post["time"] - end).abs().idxmin()
                    nearest_post = post.loc[idx]
                cloud = pd.to_numeric(post["cloud_percent"], errors="coerce") if sensor == "S2" else pd.Series(dtype=float)
                rows.append({
                    "event_id": event["event_id"],
                    "event_peak_utc": peak.isoformat(),
                    "threshold": "P95",
                    "sensor": sensor,
                    "window_days": days,
                    "pre_event_scene_items": int(pre["item_id"].nunique()),
                    "post_event_scene_items": int(post["item_id"].nunique()),
                    "nearest_pre_scene_utc": nearest_pre["acquisition_utc"] if nearest_pre is not None else "",
                    "nearest_pre_item_id": nearest_pre["item_id"] if nearest_pre is not None else "",
                    "nearest_post_scene_utc": nearest_post["acquisition_utc"] if nearest_post is not None else "",
                    "nearest_post_item_id": nearest_post["item_id"] if nearest_post is not None else "",
                    "post_S2_tile_cloud_median_percent": float(cloud.median()) if len(cloud.dropna()) else np.nan,
                })
    return pd.DataFrame(rows)


def main() -> None:
    if not WAVE_FILE.exists():
        raise SystemExit("Run Scripts/06_download_ibi_wave_forcing.py --download first.")
    if not AUDIT_FILE.exists():
        raise SystemExit("Run Scripts/07_audit_ibi_wave_forcing.py first.")

    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
    bbox = config["sites"][0]["bbox_wgs84"]
    center_lon = (float(bbox["west"]) + float(bbox["east"])) / 2
    center_lat = (float(bbox["south"]) + float(bbox["north"])) / 2
    min_sep = int(config["storm_event_rule"].get("minimum_separation_hours", MIN_SEPARATION_HOURS))

    grid = pd.read_csv(AUDIT_FILE)
    grid = grid[grid["VHM0_valid_fraction"] >= 0.90].copy()
    if grid.empty:
        raise SystemExit("No wave grid cell meets the 90% valid-hour support criterion.")
    grid["distance_km"] = grid.apply(
        lambda r: distance_km(r["longitude"], r["latitude"], center_lon, center_lat), axis=1
    )
    grid = grid.sort_values("distance_km").reset_index(drop=True)

    with xr.open_dataset(WAVE_FILE) as ds:
        time_name = next((n for n in ("time", "valid_time", "t") if n in ds.coords), None)
        lat_name = next((n for n in ("latitude", "lat", "y") if n in ds.coords), None)
        lon_name = next((n for n in ("longitude", "lon", "x") if n in ds.coords), None)
        if not time_name or not lat_name or not lon_name or "VHM0" not in ds:
            raise SystemExit("Could not find expected time/lat/lon/VHM0 coordinates in the wave file.")
        times = pd.DatetimeIndex(pd.to_datetime(ds[time_name].values, utc=True))
        da = ds["VHM0"].transpose(time_name, lat_name, lon_name).load()
        lat_values = np.asarray(ds[lat_name].values, dtype=float)
        lon_values = np.asarray(ds[lon_name].values, dtype=float)
        lat_grid, lon_grid = np.meshgrid(lat_values, lon_values, indexing="ij")
        hs_grid = da.to_masked_array(copy=True).filled(np.nan).astype(float)

        event_rows: list[dict] = []
        threshold_rows: list[dict] = []
        for node_index, node in grid.iterrows():
            iy = int(np.argmin(np.abs(lat_grid[:, 0] - float(node["latitude"]))))
            ix = int(np.argmin(np.abs(lon_grid[0, :] - float(node["longitude"]))))
            node_id = f"node_{node_index + 1}"
            values = hs_grid[:, iy, ix]
            frame = pd.DataFrame({"time": times, "VHM0": values}).dropna()
            frame["season"] = frame["time"].dt.month.map(season_name)

            for label, quantile in PERCENTILES.items():
                thresholds_by_season = frame.groupby("season")["VHM0"].quantile(quantile)
                for season, threshold in thresholds_by_season.items():
                    threshold_rows.append({
                        "node_id": node_id,
                        "longitude": float(node["longitude"]),
                        "latitude": float(node["latitude"]),
                        "distance_from_AOI_center_km_approx": float(node["distance_km"]),
                        "threshold": label,
                        "quantile": quantile,
                        "season": season,
                        "sample_hours": int((frame["season"] == season).sum()),
                        "threshold_VHM0_m": float(threshold),
                    })
                threshold_values = frame["season"].map(thresholds_by_season).to_numpy(dtype=float)
                rows = cluster_exceedances(
                    pd.DatetimeIndex(frame["time"]),
                    frame["VHM0"].to_numpy(dtype=float),
                    threshold_values,
                    node_id,
                    label,
                    min_sep,
                )
                for row in rows:
                    row.update({
                        "longitude": float(node["longitude"]),
                        "latitude": float(node["latitude"]),
                        "distance_from_AOI_center_km_approx": float(node["distance_km"]),
                        "minimum_separation_hours": min_sep,
                    })
                    event_rows.append(row)

    events = pd.DataFrame(event_rows)
    if events.empty:
        raise SystemExit("No threshold-exceedance event candidates were found.")
    events = events.sort_values(["threshold", "node_id", "peak_utc"]).reset_index(drop=True)
    events.insert(0, "event_id", [f"E{i:04d}" for i in range(1, len(events) + 1)])

    OUT.mkdir(parents=True, exist_ok=True)
    events.to_csv(OUT / "storm_event_candidates_by_node_threshold.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(threshold_rows).to_csv(
        OUT / "storm_seasonal_thresholds_by_node.csv", index=False, encoding="utf-8-sig"
    )

    primary_node = "node_1"
    primary_events = events[(events["node_id"] == primary_node) & (events["threshold"] == "P95")].copy()
    primary_events.to_csv(OUT / "storm_event_candidates_primary_P95.csv", index=False, encoding="utf-8-sig")
    support = scene_support(primary_events)
    if not support.empty:
        support.to_csv(OUT / "storm_event_scene_support.csv", index=False, encoding="utf-8-sig")

    report = {
        "wave_file": str(WAVE_FILE),
        "analysis_period_utc": [times.min().isoformat(), times.max().isoformat()],
        "primary_node": {
            "node_id": primary_node,
            "longitude": float(grid.iloc[0]["longitude"]),
            "latitude": float(grid.iloc[0]["latitude"]),
            "distance_from_AOI_center_km_approx": float(grid.iloc[0]["distance_km"]),
        },
        "eligible_grid_nodes": int(len(grid)),
        "percentiles": PERCENTILES,
        "minimum_peak_separation_hours": min_sep,
        "event_count_primary_P95": int(len(primary_events)),
        "event_counts_by_node_threshold": {
            f"{node}_{threshold}": int(len(group))
            for (node, threshold), group in events.groupby(["node_id", "threshold"])
        },
        "event_definition": (
            "Season-specific hourly VHM0 quantile; contiguous exceedance clusters separated by less "
            "than the configured 72 h are merged. Event candidates are forcing thresholds, not measured beach impacts."
        ),
        "interpretation": (
            "The closest of two adjacent regional model cells is primary; the other wet cell and P90/P97.5 "
            "are sensitivities. Event dates require review against model support and scene coverage."
        ),
    }
    (OUT / "storm_event_detection_summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("Storm-event candidate detection complete; source NetCDF and scene catalog were read only.")
    print(
        f"Wet grid cells: {len(grid)}; primary-node P95 candidates: {len(primary_events)}; "
        f"threshold sensitivities: P90, P95, P97.5."
    )
    print(f"Outputs: {OUT}")
    print("Event candidates indicate regional wave-threshold exceedance, not measured erosion or sediment flux.")


if __name__ == "__main__":
    main()
