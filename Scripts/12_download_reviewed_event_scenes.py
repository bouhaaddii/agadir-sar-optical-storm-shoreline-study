from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.windows import Window, from_bounds
from rasterio.warp import reproject, transform_bounds

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SELECTION = ROOT / "Results/Tables/Storm_Events/storm_event_pilot_scene_selection.csv"
S1_ASSETS = ("vv", "vh")
S2_ASSETS = ("B02_10m", "B03_10m", "B04_10m", "B08_10m", "B11_20m", "B12_20m", "SCL_20m")


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


def valid_existing_asset(path: Path, sensor: str, item_id: str, asset: str) -> bool:
    """Only skip a prior output when it is readable and has its provenance and map grid."""
    if not path.exists():
        return False
    try:
        with rasterio.open(path) as src:
            tags = src.tags()
            return (
                src.width > 0 and src.height > 0 and src.count == 1
                and src.crs == CRS.from_epsg(32629)
                and src.transform != rasterio.Affine.identity()
                and tags.get("stac_item") == item_id
                and tags.get("asset") == asset
                and (sensor == "S1" or tags.get("pixel_transfer_method") == "direct source COG window read to GeoTIFF")
            )
    except Exception:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Preview or download AOI-clipped Sentinel-1/2 COG assets explicitly selected in the pilot CSV."
    )
    parser.add_argument("--selection-file", default=str(DEFAULT_SELECTION))
    parser.add_argument("--download", action="store_true", help="Transfer selected COG assets; default is preview only.")
    args = parser.parse_args()
    table = Path(args.selection_file)
    if not table.is_absolute():
        table = ROOT / table
    if not table.exists():
        raise SystemExit(f"Selection file not found: {table}")

    with table.open(newline="", encoding="utf-8-sig") as stream:
        selected = [row for row in csv.DictReader(stream)
                    if row.get("selected_for_download", "").strip().upper() == "YES"]
    if not selected:
        print(f"No row is marked YES in {table}; no download started.")
        return

    unique: dict[str, dict] = {}
    for row in selected:
        unique.setdefault(row["item_id"], row)
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
    bbox = config["sites"][0]["bbox_wgs84"]
    plan: list[tuple[dict, str, str, str]] = []
    for row in unique.values():
        assets = json.loads(row["assets_json"])
        sensor = row["sensor"].upper()
        requested_assets = S1_ASSETS if sensor == "S1" else S2_ASSETS if sensor == "S2" else ()
        for asset in requested_assets:
            if asset in assets:
                plan.append((row, sensor, asset, assets[asset]))
    if not plan:
        raise SystemExit("Selected scene rows contained no recognized Sentinel-1/2 COG assets.")

    print("Storm-scene download plan")
    print(f"Selected scene rows: {len(selected)}; unique products: {len(unique)}; COG assets: {len(plan)}")
    print(f"AOI: {bbox}")
    print("S1 assets: VV/VH; S2 assets: B02/B03/B04/B08, B11/B12, SCL.")
    if not args.download:
        print("Preview only; no data were downloaded. Add --download to transfer and clip the selected assets.")
        return

    # Fail once before creating partial outputs if CDSE object-storage credentials are unavailable.
    aws_profile = os.environ.get("AWS_PROFILE", "default")
    gdal_s3_options = {
        "AWS_PROFILE": aws_profile,
        "AWS_S3_ENDPOINT": "eodata.dataspace.copernicus.eu",
        "AWS_REGION": "default",
        "AWS_VIRTUAL_HOSTING": "FALSE",
    }
    probe_href = plan[0][3]
    try:
        with rasterio.Env(**gdal_s3_options):
            with rasterio.open(probe_href) as probe:
                probe.read(1, window=((0, 1), (0, 1)))
    except Exception as exc:
        raise SystemExit(
            "CDSE S3 access check failed before any files were downloaded. "
            "Generate Copernicus Data Space S3 access/secret keys at "
            "https://eodata-s3keysmanager.dataspace.copernicus.eu/ and store them in "
            "%USERPROFILE%\\.aws\\credentials under [default] as aws_access_key_id and "
            "aws_secret_access_key. These are separate from Copernicus Marine credentials. "
            "Do not paste the keys into this project or chat. "
            f"Probe error: {type(exc).__name__}: {exc}"
        ) from exc
    print(f"CDSE S3 access check passed (AWS profile: {aws_profile}); starting AOI-clipped transfers.", flush=True)

    written = 0
    skipped = 0
    failures: list[str] = []
    for index, (row, sensor, asset, href) in enumerate(plan, start=1):
        date = row["acquisition_utc"][:10].replace("-", "")
        directory = ROOT / "Data/Raw/Event_Scenes" / sensor
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{date}_{safe_name(row['item_id'])}_{asset}.tif"
        if valid_existing_asset(target, sensor, row["item_id"], asset):
            skipped += 1
            print(f"{index}/{len(plan)} present; skipped {target.name}", flush=True)
            continue
        if target.exists():
            print(f"  replacing stale or ungeoreferenced output: {target.name}", flush=True)
        temp = target.with_suffix(target.suffix + ".partial")
        try:
            print(f"{index}/{len(plan)} {sensor} {date} {row['item_id']} {asset}", flush=True)
            with rasterio.Env(**gdal_s3_options):
                with rasterio.open(href) as src:
                    if sensor == "S1":
                        # CDSE Sentinel-1 GRD COGs carry GCPs in geographic coordinates but
                        # have no affine CRS/transform. Reproject those GCPs to a local UTM grid.
                        gcps, gcp_crs = src.gcps
                        if not gcps or gcp_crs is None:
                            raise RuntimeError("Sentinel-1 COG has no usable GCP georeferencing.")
                        dst_crs = CRS.from_epsg(32629)
                        left, bottom, right, top = transform_bounds(
                            "EPSG:4326", dst_crs, bbox["west"], bbox["south"],
                            bbox["east"], bbox["north"], densify_pts=21,
                        )
                        resolution = 10.0
                        left = math.floor(left / resolution) * resolution
                        bottom = math.floor(bottom / resolution) * resolution
                        right = math.ceil(right / resolution) * resolution
                        top = math.ceil(top / resolution) * resolution
                        width = max(1, int(round((right - left) / resolution)))
                        height = max(1, int(round((top - bottom) / resolution)))
                        dst_transform = from_origin(left, top, resolution, resolution)
                        dst_nodata = src.nodata if src.nodata is not None else 0
                        destination = np.full((height, width), dst_nodata, dtype=src.dtypes[0])
                        reproject(
                            source=rasterio.band(src, 1),
                            destination=destination,
                            gcps=gcps,
                            src_crs=gcp_crs,
                            src_nodata=src.nodata,
                            dst_transform=dst_transform,
                            dst_crs=dst_crs,
                            dst_nodata=dst_nodata,
                            resampling=Resampling.nearest,
                            num_threads=2,
                        )
                        profile = {
                            "driver": "GTiff", "height": height, "width": width, "count": 1,
                            "dtype": src.dtypes[0], "crs": dst_crs, "transform": dst_transform,
                            "nodata": dst_nodata, "compress": "deflate",
                        }
                        with rasterio.open(temp, "w", **profile) as dst:
                            dst.write(destination, 1)
                            dst.update_tags(
                                source_href=href,
                                stac_item=row["item_id"],
                                acquisition_utc=row["acquisition_utc"],
                                asset=asset,
                                pilot_event_ids=row.get("event_ids", ""),
                                pilot_roles=row.get("roles", ""),
                                georeferencing_method="source GCPs in EPSG:4326 reprojected to EPSG:32629",
                                output_resampling="nearest; 10 m grid",
                                product_interpretation="source COG values; not radiometrically or shoreline validated",
                            )
                    else:
                        if src.crs is None or src.transform == rasterio.Affine.identity():
                            raise RuntimeError(f"Sentinel-2 asset {asset} has no usable CRS/affine georeferencing.")
                        projected = transform_bounds(
                            "EPSG:4326", src.crs, bbox["west"], bbox["south"],
                            bbox["east"], bbox["north"], densify_pts=21,
                        )
                        window = from_bounds(*projected, transform=src.transform).round_offsets().round_lengths()
                        window = window.intersection(Window(0, 0, src.width, src.height))
                        if window.width <= 0 or window.height <= 0:
                            raise RuntimeError("The configured AOI does not intersect this asset.")
                        # The source assets are JPEG2000. Do not carry the JP2 driver
                        # profile into a .tif output: write a real GeoTIFF with the
                        # source CRS and cropped affine transform explicitly assigned.
                        profile = src.profile.copy()
                        profile.update(
                            driver="GTiff", crs=src.crs,
                            height=int(window.height), width=int(window.width),
                            count=src.count, dtype=src.dtypes[0],
                            transform=src.window_transform(window), compress="deflate",
                        )
                        with rasterio.open(temp, "w", **profile) as dst:
                            dst.write(src.read(window=window))
                            dst.update_tags(
                                source_href=href,
                                stac_item=row["item_id"],
                                acquisition_utc=row["acquisition_utc"],
                                asset=asset,
                                pilot_event_ids=row.get("event_ids", ""),
                                pilot_roles=row.get("roles", ""),
                                georeferencing_method="native Sentinel-2 source affine and AOI pixel window",
                                pixel_transfer_method="direct source COG window read to GeoTIFF",
                                product_interpretation="direct source COG pixel values; not shoreline-validated",
                            )
            temp.replace(target)
            stale_aux = target.with_suffix(target.suffix + ".partial.aux.xml")
            if stale_aux.exists():
                stale_aux.unlink()
            written += 1
            print(f"  clipped file: {target.stat().st_size / 1e6:.2f} MB", flush=True)
        except Exception as exc:
            failures.append(f"{row['item_id']} {asset}: {type(exc).__name__}: {exc}")
            if temp.exists():
                temp.unlink()
            print(f"  failed: {type(exc).__name__}: {exc}", flush=True)

    print(f"Transfer summary: wrote {written}; already present {skipped}; failures {len(failures)}")
    failure_file = ROOT / "Results/Tables/Storm_Events/event_scene_download_failures.txt"
    if failures:
        failure_file.write_text("\n".join(failures) + "\n", encoding="utf-8")
        print(f"Failure list: {failure_file}")
    else:
        # Refresh this status file on every successful run so an earlier failure list
        # cannot be mistaken for the result of the latest transfer.
        previous_failures = failure_file.read_text(encoding="utf-8") if failure_file.exists() else ""
        if previous_failures.strip() and not previous_failures.lstrip().startswith("No transfer failures"):
            archive = failure_file.with_name("event_scene_download_failures_previous.txt")
            if archive.exists():
                archive = failure_file.with_name("event_scene_download_failures_previous_latest.txt")
            archive.write_text(previous_failures, encoding="utf-8")
            print(f"Archived prior failure list: {archive}")
        failure_file.write_text("No transfer failures in the latest run.\n", encoding="utf-8")
        print(f"Current transfer status: {failure_file}")
    print("Downloaded files are AOI-clipped inputs; no scene QA or waterline was accepted automatically.")


if __name__ == "__main__":
    main()
