from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import copernicusmarine
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATASET_ID = "cmems_mod_ibi_phy-ssh_my_0.027deg_PT1H-m"
VARIABLE = "zos"
OUTPUT = ROOT / "Data/Raw/Forcing/IBI_ssh_Anza_scene_times_hourly_expanded.nc"
MANIFEST = ROOT / "Data/Manifests/ibi_ssh_scene_time_download_manifest.json"
REVIEW = ROOT / "Results/QC/Event_Scenes/Visual_Review/event_scene_visual_review_template.csv"
S2_POSITIONS = ROOT / "Results/QC/Event_Scenes/S2_Candidate_Waterlines/Method_Agreement/s2_candidate_method_consensus_30m_positions.csv"
BBOX_BUFFER_DEG = 0.08


def utc(value: str | pd.Timestamp) -> datetime:
    t = pd.Timestamp(value)
    if t.tzinfo is None:
        t = t.tz_localize("UTC")
    return t.tz_convert("UTC").to_pydatetime()


def current_dataset_bounds() -> tuple[datetime, datetime, str]:
    cat = copernicusmarine.describe(dataset_id=DATASET_ID, disable_progress_bar=True)
    datasets = [d for product in cat.products for d in product.datasets if d.dataset_id == DATASET_ID]
    if not datasets or not datasets[0].versions:
        raise RuntimeError(f"No current metadata returned for {DATASET_ID}.")
    version = datasets[0].versions[0]
    part = next((p for p in version.parts if p.name == "default"), version.parts[0])
    service = next((s for s in part.services if s.service_name in {"arco-time-series", "geoseries"}), part.services[0])
    variables = {v.short_name: v for v in service.variables}
    if VARIABLE not in variables:
        raise RuntimeError(f"Variable {VARIABLE} not present in {DATASET_ID} metadata.")
    coords = [c for c in variables[VARIABLE].coordinates if c.coordinate_id == "time"]
    if not coords:
        raise RuntimeError("No time coordinate extent returned by catalogue.")
    starts = [c.minimum_value for c in coords if c.minimum_value is not None]
    ends = [c.maximum_value for c in coords if c.maximum_value is not None]
    if not starts or not ends:
        raise RuntimeError("Catalogue time bounds are empty.")
    return (datetime.fromtimestamp(min(starts) / 1000, tz=timezone.utc),
            datetime.fromtimestamp(max(ends) / 1000, tz=timezone.utc), version.label)


def accepted_scene_window() -> tuple[datetime, datetime, int]:
    if not REVIEW.exists() or not S2_POSITIONS.exists():
        raise SystemExit("Run the scene review and S2 agreement stage first.")
    review = pd.read_csv(REVIEW, low_memory=False)
    s1 = review[(review.sensor.astype(str).str.upper() == "S1") &
                (review.visual_decision_ACCEPT_REJECT.astype(str).str.upper() == "ACCEPT")]
    s1_times = pd.to_datetime(s1.acquisition_utc, utc=True, errors="coerce").dropna()
    s2 = pd.read_csv(S2_POSITIONS, usecols=["item_id", "acquisition_utc"], low_memory=False)
    s2_times = pd.to_datetime(s2.acquisition_utc, utc=True, errors="coerce").dropna()
    times = pd.concat([s1_times, s2_times], ignore_index=True).drop_duplicates()
    if times.empty:
        raise SystemExit("No accepted scene times were found.")
    # Request full UTC dates to retain nearest-hour support at either edge.
    start = utc(times.min().normalize())
    end = utc(times.max().normalize() + pd.Timedelta(days=1) - pd.Timedelta(seconds=1))
    return start, end, int(len(times))


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview or download IBI hourly SSH at accepted Anza image dates.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Check dataset coverage and request size only.")
    mode.add_argument("--download", action="store_true", help="Download the hourly subset.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output file.")
    args = parser.parse_args()
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
    site_bbox = config["sites"][0]["bbox_wgs84"]
    # Include adjacent regional-model cells so wet-node support can be assessed,
    # rather than requesting only the small raster footprint of the coastline.
    bbox = {
        "west": float(site_bbox["west"]) - BBOX_BUFFER_DEG,
        "south": float(site_bbox["south"]) - BBOX_BUFFER_DEG,
        "east": float(site_bbox["east"]) + BBOX_BUFFER_DEG,
        "north": float(site_bbox["north"]) + BBOX_BUFFER_DEG,
    }
    scene_start, scene_end, scene_dates = accepted_scene_window()
    available_start, available_end, version = current_dataset_bounds()
    start, end = max(scene_start, available_start), min(scene_end, available_end)
    if start > end:
        raise SystemExit("Accepted scene dates do not overlap current IBI SSH coverage.")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    print("IBI multi-year hourly sea-surface-height subset")
    print(f"Dataset: {DATASET_ID}; catalogue version: {version}")
    print(f"Variable: {VARIABLE} (sea-surface height above geoid, m)")
    print(f"Accepted scene dates: {scene_dates}; requested UTC: {scene_start.isoformat()} to {scene_end.isoformat()}")
    print(f"Available UTC: {available_start.isoformat()} to {available_end.isoformat()}")
    print(f"Effective subset UTC: {start.isoformat()} to {end.isoformat()}")
    print(f"Original AOI: {site_bbox}; model-support box (+/-{BBOX_BUFFER_DEG:.2f} degrees): {bbox}")
    print(f"Output: {OUTPUT}")
    print("Use only relative model anomalies; this is not a local gauge or a verified datum tie.")
    if args.download and OUTPUT.exists() and not args.overwrite:
        raise SystemExit(f"Output exists; inspect it or use --overwrite: {OUTPUT}")
    response = copernicusmarine.subset(
        dataset_id=DATASET_ID,
        variables=[VARIABLE],
        minimum_longitude=float(bbox["west"]), maximum_longitude=float(bbox["east"]),
        minimum_latitude=float(bbox["south"]), maximum_latitude=float(bbox["north"]),
        start_datetime=start.strftime("%Y-%m-%dT%H:%M:%S"),
        end_datetime=end.strftime("%Y-%m-%dT%H:%M:%S"),
        output_directory=str(OUTPUT.parent), output_filename=OUTPUT.name,
        file_format="netcdf", dry_run=args.dry_run, overwrite=args.overwrite,
        disable_progress_bar=False,
    )
    manifest = {
        "dataset_id": DATASET_ID, "catalogue_version": version, "variable": VARIABLE,
        "requested_scene_dates": int(scene_dates), "requested_start_utc": scene_start.isoformat(),
        "requested_end_utc": scene_end.isoformat(), "available_start_utc": available_start.isoformat(),
        "available_end_utc": available_end.isoformat(), "effective_start_utc": start.isoformat(),
        "effective_end_utc": end.isoformat(), "original_aoi_wgs84": site_bbox,
        "model_support_bbox_wgs84": bbox, "model_support_buffer_deg": BBOX_BUFFER_DEG,
        "dry_run": bool(args.dry_run),
        "output_path": str(OUTPUT), "output_exists": OUTPUT.exists(),
        "output_bytes": OUTPUT.stat().st_size if OUTPUT.exists() else None,
        "response": str(response),
        "interpretation": "Regional hourly model SSH above geoid; relative anomalies only, not local gauge validation or a datum tie.",
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.dry_run:
        print("Dry run complete; no file was downloaded. Review the extent and transfer estimate.")
    else:
        print(f"Download complete: {OUTPUT.exists()}; size={OUTPUT.stat().st_size / 1e6:.2f} MB")
        print("Next: run Script 31 to audit timing, wet-cell support, and relative SSH anomalies.")
    print(f"Manifest: {MANIFEST}")


if __name__ == "__main__":
    main()
