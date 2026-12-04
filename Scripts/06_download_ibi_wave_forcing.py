from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import copernicusmarine

ROOT = Path(__file__).resolve().parents[1]
DATASET_ID = "cmems_mod_ibi_wav_my_0.027deg_PT1H-i"
VARIABLES = ["VHM0", "VTPK", "VMDR"]
OUTPUT = ROOT / "Data/Raw/Forcing/IBI_waves_Anza_hourly.nc"
MANIFEST = ROOT / "Data/Manifests/ibi_wave_download_manifest.json"


def utc_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def catalogue_time_bounds() -> tuple[datetime, datetime, str]:
    catalogue = copernicusmarine.describe(
        dataset_id=DATASET_ID, disable_progress_bar=True
    )
    datasets = [
        dataset
        for product in catalogue.products
        for dataset in product.datasets
        if dataset.dataset_id == DATASET_ID
    ]
    if not datasets or not datasets[0].versions:
        raise RuntimeError(f"No current metadata returned for {DATASET_ID}.")

    version = datasets[0].versions[0]
    part = next((p for p in version.parts if p.name == "default"), version.parts[0])
    service = next(
        (s for s in part.services if s.service_name in {"arco-time-series", "geoseries"}),
        part.services[0],
    )
    variables = {v.short_name: v for v in service.variables}
    missing = sorted(set(VARIABLES) - set(variables))
    if missing:
        raise RuntimeError(f"Requested variables absent from current dataset metadata: {missing}")

    time_coords = [
        c for v in variables.values() for c in v.coordinates if c.coordinate_id == "time"
    ]
    if not time_coords:
        raise RuntimeError("No time-coordinate extent was returned by the dataset catalogue.")
    minimum = min(c.minimum_value for c in time_coords if c.minimum_value is not None)
    maximum = max(c.maximum_value for c in time_coords if c.maximum_value is not None)
    # The catalogue encodes this dataset time axis in milliseconds since Unix epoch.
    start = datetime.fromtimestamp(minimum / 1000, tz=timezone.utc)
    end = datetime.fromtimestamp(maximum / 1000, tz=timezone.utc)
    return start, end, version.label


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Preview or download the open IBI hourly wave subset for Anza."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Check the request; download nothing.")
    mode.add_argument("--download", action="store_true", help="Download the selected subset.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output file.")
    args = parser.parse_args()

    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
    site = config["sites"][0]
    bbox = site["bbox_wgs84"]
    requested_start = utc_datetime(config["date_start"] + "T00:00:00Z")
    requested_end = utc_datetime(config["date_end"] + "T23:59:59Z")
    dataset_start, dataset_end, version = catalogue_time_bounds()
    start = max(requested_start, dataset_start)
    end = min(requested_end, dataset_end)
    if start > end:
        raise SystemExit("The project dates do not overlap the dataset coverage.")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    print("IBI hourly multi-year wave reanalysis")
    print(f"Dataset: {DATASET_ID}; catalogue version: {version}")
    print("Variables:", ", ".join(VARIABLES))
    print(f"Requested UTC dates: {requested_start.isoformat()} to {requested_end.isoformat()}")
    print(f"Available UTC dates: {dataset_start.isoformat()} to {dataset_end.isoformat()}")
    print(f"Effective subset UTC dates: {start.isoformat()} to {end.isoformat()}")
    print(f"Anza bounding box: {bbox}")
    print(f"Output: {OUTPUT}")
    print("Regional wave context only; this is not a surf-zone observation or local gauge.")

    if OUTPUT.exists() and args.download and not args.overwrite:
        raise SystemExit("Output already exists. Inspect it, or rerun with --overwrite to replace it.")

    result = copernicusmarine.subset(
        dataset_id=DATASET_ID,
        variables=VARIABLES,
        minimum_longitude=float(bbox["west"]),
        maximum_longitude=float(bbox["east"]),
        minimum_latitude=float(bbox["south"]),
        maximum_latitude=float(bbox["north"]),
        start_datetime=start.strftime("%Y-%m-%dT%H:%M:%S"),
        end_datetime=end.strftime("%Y-%m-%dT%H:%M:%S"),
        output_directory=str(OUTPUT.parent),
        output_filename=OUTPUT.name,
        file_format="netcdf",
        dry_run=args.dry_run,
        overwrite=args.overwrite,
        disable_progress_bar=False,
    )

    manifest = {
        "dataset_id": DATASET_ID,
        "catalogue_version": version,
        "variables": VARIABLES,
        "requested_start_utc": requested_start.isoformat(),
        "requested_end_utc": requested_end.isoformat(),
        "available_start_utc": dataset_start.isoformat(),
        "available_end_utc": dataset_end.isoformat(),
        "effective_start_utc": start.isoformat(),
        "effective_end_utc": end.isoformat(),
        "bbox_wgs84": bbox,
        "dry_run": bool(args.dry_run),
        "output_path": str(OUTPUT),
        "output_exists": OUTPUT.exists(),
        "output_bytes": OUTPUT.stat().st_size if OUTPUT.exists() else None,
        "response": str(result),
        "interpretation": "Regional model forcing; not a surf-zone measurement or a gauge validation.",
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.dry_run:
        print("Dry run complete; no new data were downloaded.")
        print("Review the actual extent and estimated size before running with --download.")
    else:
        print(f"Download request complete. Output exists: {OUTPUT.exists()}")
        if OUTPUT.exists():
            print(f"File size: {OUTPUT.stat().st_size / 1e6:.2f} MB")
        print("Next: inspect NetCDF dates, grid, variables and missing values before event analysis.")
    print(f"Request manifest: {MANIFEST}")


if __name__ == "__main__":
    main()
