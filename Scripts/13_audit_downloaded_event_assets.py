from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "Results/Tables/Storm_Events/storm_event_pilot_scene_selection.csv"
RAW = ROOT / "Data/Raw/Event_Scenes"
OUT = ROOT / "Results/QC/Event_Scenes"
ASSET_MAP = {"S1": ("vv", "vh"), "S2": ("B02_10m", "B03_10m", "B04_10m", "B08_10m", "B11_20m", "B12_20m", "SCL_20m")}


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit downloaded event-scene GeoTIFFs.")
    parser.add_argument("--selection-file", default=str(SELECTION))
    parser.add_argument("--output-dir", default=str(OUT))
    args = parser.parse_args()
    selection_path = Path(args.selection_file)
    if not selection_path.is_absolute():
        selection_path = ROOT / selection_path
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = ROOT / output_dir
    if not selection_path.exists():
        raise SystemExit(f"Selection file not found: {selection_path}")
    selection = pd.read_csv(selection_path, low_memory=False)
    selection = selection[selection["selected_for_download"].astype(str).str.upper() == "YES"]
    if selection.empty:
        raise SystemExit("No selected products found in the pilot selection table.")

    rows: list[dict] = []
    complete_products = 0
    for _, product in selection.drop_duplicates("item_id").iterrows():
        sensor = str(product["sensor"]).upper()
        date = str(product["acquisition_utc"])[:10].replace("-", "")
        folder = RAW / sensor
        expected = ASSET_MAP.get(sensor, ())
        product_ok = bool(expected)
        for asset in expected:
            path = folder / f"{date}_{product['item_id']}_{asset}.tif"
            item = {
                "item_id": product["item_id"],
                "sensor": sensor,
                "acquisition_utc": product["acquisition_utc"],
                "asset": asset,
                "path": str(path),
                "exists": path.exists(),
                "size_bytes": path.stat().st_size if path.exists() else 0,
                "readable": False,
                "width": np.nan,
                "height": np.nan,
                "count": np.nan,
                "crs": "",
                "transform": "",
                "georeferenced": False,
                "dtype": "",
                "nodata": np.nan,
                "valid_pixel_fraction": np.nan,
                "min": np.nan,
                "max": np.nan,
                "tag_item_matches": False,
                "pixel_transfer_method": "",
                "direct_source_pixel_transfer": False,
                "georeferencing_method": "",
                "georeferencing_method_matches_sensor": False,
                "error": "",
            }
            if item["exists"]:
                try:
                    with rasterio.open(path) as src:
                        values = src.read(1, masked=True)
                        data = np.asarray(values.compressed())
                        transform_is_identity = src.transform == rasterio.Affine.identity()
                        tags = src.tags()
                        expected_georeferencing = (
                            "source GCPs in EPSG:4326 reprojected to EPSG:32629"
                            if sensor == "S1"
                            else "native Sentinel-2 source affine and AOI pixel window"
                        )
                        direct_source_pixels = (
                            sensor != "S2"
                            or tags.get("pixel_transfer_method")
                            == "direct source COG window read to GeoTIFF"
                        )
                        item.update({
                            "readable": True,
                            "width": src.width,
                            "height": src.height,
                            "count": src.count,
                            "crs": str(src.crs),
                            "transform": str(tuple(src.transform)[:6]),
                            "georeferenced": bool(src.crs is not None and not transform_is_identity),
                            "dtype": src.dtypes[0],
                            "nodata": src.nodata,
                            "valid_pixel_fraction": float(data.size / (src.width * src.height)) if src.width * src.height else np.nan,
                            "min": float(data.min()) if data.size else np.nan,
                            "max": float(data.max()) if data.size else np.nan,
                            "tag_item_matches": tags.get("stac_item") == product["item_id"],
                            "pixel_transfer_method": tags.get("pixel_transfer_method", ""),
                            "direct_source_pixel_transfer": direct_source_pixels,
                            "georeferencing_method": tags.get("georeferencing_method", ""),
                            "georeferencing_method_matches_sensor": tags.get("georeferencing_method") == expected_georeferencing,
                        })
                except Exception as exc:
                    item["error"] = f"{type(exc).__name__}: {exc}"
            else:
                item["error"] = "Missing file."
            if item["readable"] and not item["georeferenced"]:
                item["error"] = "Readable, but missing CRS or a non-identity map transform."
            product_ok = (
                product_ok and item["readable"] and item["georeferenced"]
                and item["tag_item_matches"] and item["direct_source_pixel_transfer"]
                and item["georeferencing_method_matches_sensor"]
            )
            rows.append(item)
        complete_products += int(product_ok)

    output_dir.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(rows)
    table.to_csv(output_dir / "event_scene_asset_audit.csv", index=False, encoding="utf-8-sig")
    summary = {
        "selected_unique_products": int(selection["item_id"].nunique()),
        "asset_rows_expected": int(len(rows)),
        "assets_present_and_readable": int(table["readable"].sum()),
        "assets_georeferenced": int(table["georeferenced"].sum()),
        "assets_with_matching_item_tags": int(table["tag_item_matches"].sum()),
        "assets_with_direct_source_pixel_transfer": int(table["direct_source_pixel_transfer"].sum()),
        "assets_with_expected_sensor_georeferencing_tag": int(table["georeferencing_method_matches_sensor"].sum()),
        "products_complete_for_requested_assets": int(complete_products),
        "product_count_by_sensor": selection.drop_duplicates("item_id")["sensor"].value_counts().to_dict(),
        "read_only": True,
        "interpretation": "This checks file integrity and metadata only. It does not assess pixel-level image quality or accept shoreline candidates.",
    }
    summary["selection_file"] = str(selection_path)
    (output_dir / "event_scene_asset_audit_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Downloaded event-scene asset audit complete; source imagery was read only.")
    print(f"Complete products: {complete_products}/{summary['selected_unique_products']}; readable assets: {summary['assets_present_and_readable']}/{len(rows)}")
    print(f"Audit: {output_dir}")
    print("File integrity is not visual scene QA or shoreline validation.")


if __name__ == "__main__":
    main()
