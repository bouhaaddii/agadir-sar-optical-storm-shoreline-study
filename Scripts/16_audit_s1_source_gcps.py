from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
SELECTION = ROOT / "Results/Tables/Storm_Events/storm_event_pilot_scene_selection.csv"
OUT = ROOT / "Results/QC/Event_Scenes/Source_Georeferencing"


def main() -> None:
    if not SELECTION.exists():
        raise SystemExit(f"Pilot selection not found: {SELECTION}")
    aoi = next(s["bbox_wgs84"] for s in CONFIG["sites"] if s["site_id"] == "Anza_Agadir")
    rows = pd.read_csv(SELECTION, low_memory=False)
    rows = rows[
        (rows["sensor"].astype(str).str.upper() == "S1")
        & (rows["selected_for_download"].astype(str).str.upper() == "YES")
    ].drop_duplicates("item_id")
    if rows.empty:
        raise SystemExit("No selected Sentinel-1 products were found.")

    profile = os.environ.get("AWS_PROFILE", "default")
    gdal_options = {
        "AWS_PROFILE": profile,
        "AWS_S3_ENDPOINT": "eodata.dataspace.copernicus.eu",
        "AWS_REGION": "default",
        "AWS_VIRTUAL_HOSTING": "FALSE",
    }
    audits: list[dict] = []
    with rasterio.Env(**gdal_options):
        for i, product in enumerate(rows.itertuples(index=False), start=1):
            assets = json.loads(product.assets_json)
            href = assets.get("vv")
            if not href:
                audits.append({
                    "item_id": product.item_id, "acquisition_utc": product.acquisition_utc,
                    "source_href": "", "gcp_count": 0, "gcp_crs": "",
                    "gcp_lon_min": None, "gcp_lon_max": None, "gcp_lat_min": None,
                    "gcp_lat_max": None, "aoi_inside_gcp_extent": False,
                    "source_affine_crs": "", "status": "MISSING_VV_ASSET",
                })
                continue
            try:
                with rasterio.open(href) as src:
                    gcps, gcp_crs = src.gcps
                    if gcps:
                        lons = [float(g.x) for g in gcps]
                        lats = [float(g.y) for g in gcps]
                        lon_min, lon_max = min(lons), max(lons)
                        lat_min, lat_max = min(lats), max(lats)
                        aoi_covered = (
                            lon_min <= aoi["west"] and lon_max >= aoi["east"]
                            and lat_min <= aoi["south"] and lat_max >= aoi["north"]
                        )
                    else:
                        lon_min = lon_max = lat_min = lat_max = None
                        aoi_covered = False
                    status = "PASS" if gcps and gcp_crs and gcp_crs.to_epsg() == 4326 and aoi_covered else "FAIL"
                    audits.append({
                        "item_id": product.item_id,
                        "acquisition_utc": product.acquisition_utc,
                        "source_href": href,
                        "source_width": src.width,
                        "source_height": src.height,
                        "gcp_count": len(gcps),
                        "gcp_crs": str(gcp_crs) if gcp_crs else "",
                        "gcp_lon_min": lon_min,
                        "gcp_lon_max": lon_max,
                        "gcp_lat_min": lat_min,
                        "gcp_lat_max": lat_max,
                        "aoi_inside_gcp_extent": bool(aoi_covered),
                        "source_affine_crs": str(src.crs) if src.crs else "",
                        "status": status,
                    })
                    print(f"{i}/{len(rows)} {product.item_id}: GCPs={len(gcps)}, CRS={gcp_crs}, AOI covered={aoi_covered}", flush=True)
            except Exception as exc:
                audits.append({
                    "item_id": product.item_id,
                    "acquisition_utc": product.acquisition_utc,
                    "source_href": href,
                    "gcp_count": 0,
                    "gcp_crs": "",
                    "gcp_lon_min": None,
                    "gcp_lon_max": None,
                    "gcp_lat_min": None,
                    "gcp_lat_max": None,
                    "aoi_inside_gcp_extent": False,
                    "source_affine_crs": "",
                    "status": f"ERROR:{type(exc).__name__}:{exc}",
                })

    OUT.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(audits)
    table.to_csv(OUT / "s1_source_gcp_audit.csv", index=False, encoding="utf-8-sig")
    summary = {
        "selected_unique_s1_products": int(rows["item_id"].nunique()),
        "products_with_usable_epsg4326_gcps_covering_aoi": int((table["status"] == "PASS").sum()),
        "products_failed": int((table["status"] != "PASS").sum()),
        "aoi_wgs84": aoi,
        "read_only_metadata_audit": True,
        "note": "Only remote metadata/GCP records were read; no Sentinel-1 pixels or local output files were changed.",
    }
    (OUT / "s1_source_gcp_audit_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Read-only Sentinel-1 source-GCP audit complete.")
    print(f"Usable source georeferencing: {summary['products_with_usable_epsg4326_gcps_covering_aoi']}/{summary['selected_unique_s1_products']}")
    print(f"Outputs: {OUT}")


if __name__ == "__main__":
    main()
