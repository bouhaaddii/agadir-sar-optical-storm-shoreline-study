from __future__ import annotations

import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import BoundaryNorm, ListedColormap
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import Resampling, reproject
from scipy import ndimage
from pyproj import Transformer
from shapely.geometry import LineString, Point, mapping
from shapely.ops import transform as transform_geometry

ROOT = Path(__file__).resolve().parents[1]
SCENES = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/accepted_multievent_s2_scene_inventory.csv"
RAW = ROOT / "Data/Raw/Event_Scenes/S2"
OUT = ROOT / "Results/QC/Event_Scenes/MultiEvent_S2_Candidate_Waterlines"
CRS_EXPECTED = "EPSG:32629"
SCL_CLEAR = (2, 4, 5, 6)
MIN_SEGMENT_POINTS = 8
MAX_BRIDGED_ROW_GAP = 2
SCL_COLORS = ["#202020", "#ff0000", "#8c8c8c", "#7a3db8", "#00a000", "#b68b5a", "#1d58d6", "#f1cc5b", "#b9d8ff", "#4fa7ff", "#e9f3ff", "#f4f4f4"]


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


def otsu_threshold(values: np.ndarray) -> float:
    values = values[np.isfinite(values)]
    if values.size < 100 or np.nanmin(values) == np.nanmax(values):
        return 0.0
    hist, edges = np.histogram(values, bins=256, range=(-1.0, 1.0))
    probability = hist.astype(np.float64) / max(hist.sum(), 1)
    centers = (edges[:-1] + edges[1:]) / 2
    omega = np.cumsum(probability)
    mu = np.cumsum(probability * centers)
    mu_total = mu[-1]
    denom = omega * (1 - omega)
    score = np.zeros_like(denom)
    valid = denom > 0
    score[valid] = (mu_total * omega[valid] - mu[valid]) ** 2 / denom[valid]
    return float(centers[int(np.argmax(score))])


def coast_transitions(
    water: np.ndarray, valid: np.ndarray, transform: rasterio.Affine, scl: np.ndarray, method: str
) -> tuple[list[list[tuple[int, float, float]]], int]:
    labels, _ = ndimage.label(water, structure=np.ones((3, 3), dtype=np.uint8))
    # Retain only water components connected to the seaward edge of the AOI.
    edge_cols = max(2, min(5, water.shape[1] // 30))
    edge_labels = np.unique(labels[:, :edge_cols])
    edge_labels = edge_labels[edge_labels != 0]
    ocean = np.isin(labels, edge_labels) if edge_labels.size else np.zeros_like(water, dtype=bool)
    points: list[tuple[int, float, float]] = []
    for row in range(water.shape[0]):
        cols = np.flatnonzero(ocean[row])
        if not cols.size:
            continue
        col = int(cols[-1])
        if col + 1 >= water.shape[1] or not (valid[row, col] and valid[row, col + 1]):
            continue
        if ocean[row, col + 1]:
            continue
        if method == "SCL_water" and scl[row, col + 1] not in (2, 4, 5):
            continue
        # Pixel-edge location between last ocean pixel and first valid land pixel.
        x, y = transform * (col + 1, row + 0.5)
        points.append((row, float(x), float(y)))
    if not points:
        return [], 0
    segments: list[list[tuple[int, float, float]]] = []
    current = [points[0]]
    for p in points[1:]:
        if p[0] - current[-1][0] <= MAX_BRIDGED_ROW_GAP + 1:
            current.append(p)
        else:
            if len(current) >= MIN_SEGMENT_POINTS:
                segments.append(current)
            current = [p]
    if len(current) >= MIN_SEGMENT_POINTS:
        segments.append(current)
    return segments, len(points)


def stretch(array: np.ndarray, valid: np.ndarray) -> np.ndarray:
    vals = array[valid & np.isfinite(array)]
    if vals.size == 0:
        return np.zeros(array.shape, dtype=np.float32)
    lo, hi = np.percentile(vals, (2, 98))
    if hi <= lo:
        hi = lo + 1
    return np.clip((array.astype(np.float32) - lo) / (hi - lo), 0, 1) ** 0.9


def main() -> None:
    if not SCENES.exists():
        raise SystemExit(f"Accepted S2 scene inventory is missing: {SCENES}")
    scenes = pd.read_csv(SCENES, low_memory=False)
    if scenes.empty:
        raise SystemExit("No visually accepted S2 scenes are available.")
    OUT.mkdir(parents=True, exist_ok=True)
    line_records: list[dict] = []
    point_records: list[dict] = []
    quality: list[dict] = []
    pdf_path = OUT / "Figure_S2_candidate_waterlines_QA.pdf"

    with PdfPages(pdf_path) as pdf:
        for scene_i, scene in scenes.sort_values("acquisition_utc").reset_index(drop=True).iterrows():
            item_id = str(scene["item_id"])
            date = str(scene["acquisition_utc"])[:10].replace("-", "")
            assets = {name: RAW / f"{date}_{item_id}_{name}.tif" for name in ("B02_10m", "B03_10m", "B04_10m", "B08_10m", "SCL_20m")}
            absent = [str(p) for p in assets.values() if not p.exists()]
            if absent:
                quality.append({"item_id": item_id, "acquisition_utc": scene["acquisition_utc"], "status": "MISSING_ASSET", "missing_assets": ";".join(absent)})
                print(f"{scene_i + 1}/{len(scenes)} {str(scene['acquisition_utc'])[:10]}: missing assets", flush=True)
                continue
            with rasterio.open(assets["B03_10m"]) as ref:
                green = ref.read(1).astype(np.float32)
                profile = ref.profile.copy()
                transform, crs, height, width = ref.transform, ref.crs, ref.height, ref.width
            if crs is None or crs.to_string() != CRS_EXPECTED:
                raise RuntimeError(f"Unexpected CRS for {item_id}: {crs}")
            arrays = {}
            for band in ("B02_10m", "B04_10m", "B08_10m"):
                with rasterio.open(assets[band]) as ds:
                    if ds.shape != (height, width) or ds.transform != transform or ds.crs != crs:
                        raise RuntimeError(f"Band grid mismatch for {item_id}: {band}")
                    arrays[band] = ds.read(1).astype(np.float32)
            with rasterio.open(assets["SCL_20m"]) as ds:
                scl_src = ds.read(1)
                scl = np.zeros((height, width), dtype=np.uint8)
                reproject(
                    source=scl_src, destination=scl,
                    src_transform=ds.transform, src_crs=ds.crs,
                    dst_transform=transform, dst_crs=crs,
                    resampling=Resampling.nearest,
                )

            blue, red, nir = arrays["B02_10m"], arrays["B04_10m"], arrays["B08_10m"]
            denom = green + nir
            ndwi = np.divide(green - nir, denom, out=np.full(green.shape, np.nan, dtype=np.float32), where=denom != 0)
            valid = np.isin(scl, SCL_CLEAR) & np.isfinite(ndwi) & (blue > 0) & (red > 0) & (green > 0) & (nir > 0)
            if valid.sum() < 100:
                quality.append({"item_id": item_id, "acquisition_utc": scene["acquisition_utc"], "status": "LOW_VALID_SUPPORT", "valid_pixels": int(valid.sum())})
                print(f"{scene_i + 1}/{len(scenes)} {str(scene['acquisition_utc'])[:10]}: low valid support", flush=True)
                continue
            threshold = otsu_threshold(ndwi[valid])
            methods = {
                "NDWI_zero": (ndwi > 0) & valid,
                "NDWI_Otsu": (ndwi >= threshold) & valid,
                "SCL_water": (scl == 6) & valid,
            }
            line_count = 0
            points_in_scene = 0
            color = {"NDWI_zero": "#00d8ff", "NDWI_Otsu": "#ffea00", "SCL_water": "#ff4f81"}
            method_stats = {}
            for method, water in methods.items():
                segments, npoints = coast_transitions(water, valid, transform, scl, method)
                method_stats[method] = {"transition_points": npoints, "segments": len(segments)}
                points_in_scene += npoints
                for segment_i, segment in enumerate(segments):
                    geom = LineString([(p[1], p[2]) for p in segment])
                    if geom.length <= 0:
                        continue
                    line_records.append({
                        "item_id": item_id,
                        "acquisition_utc": str(scene["acquisition_utc"]),
                        "event_ids": str(scene.get("event_ids", "")),
                        "roles": str(scene.get("roles", "")),
                        "method": method,
                        "threshold": float(threshold) if method == "NDWI_Otsu" else (0.0 if method == "NDWI_zero" else None),
                        "segment_id": segment_i,
                        "transition_points": len(segment),
                        "line_length_m": float(geom.length),
                        "geometry": geom,
                    })
                    line_count += 1
                    for p in segment:
                        point_records.append({
                            "item_id": item_id,
                            "acquisition_utc": str(scene["acquisition_utc"]),
                            "event_ids": str(scene.get("event_ids", "")),
                            "roles": str(scene.get("roles", "")),
                            "method": method,
                            "threshold": float(threshold) if method == "NDWI_Otsu" else (0.0 if method == "NDWI_zero" else None),
                            "row": int(p[0]),
                            "geometry": Point(p[1], p[2]),
                        })

            rgb_valid = (blue > 0) & (green > 0) & (red > 0)
            rgb = np.dstack([stretch(red, rgb_valid), stretch(green, rgb_valid), stretch(blue, rgb_valid)])
            fig, axes = plt.subplots(1, 2, figsize=(13.2, 7.6), constrained_layout=True)
            extent = [transform.c, transform.c + transform.a * width, transform.f + transform.e * height, transform.f]
            axes[0].imshow(rgb, extent=extent, origin="upper", interpolation="nearest")
            axes[0].set_title("Sentinel-2 natural-color composite")
            axes[1].imshow(scl, extent=extent, origin="upper", cmap=ListedColormap(SCL_COLORS),
                           norm=BoundaryNorm(np.arange(-0.5, 12.5, 1), 12), interpolation="nearest")
            axes[1].set_title("SCL on the 10 m reflectance grid")
            for ax in axes:
                ax.set_xlabel("Easting (m)")
                ax.set_ylabel("Northing (m)")
            for feature in line_records:
                if feature["item_id"] != item_id:
                    continue
                x, y = feature["geometry"].xy
                axes[0].plot(x, y, color=color[feature["method"]], linewidth=1.2, label=feature["method"])
                axes[1].plot(x, y, color=color[feature["method"]], linewidth=1.2)
            handles, labels = axes[0].get_legend_handles_labels()
            if handles:
                unique = dict(zip(labels, handles))
                axes[0].legend(unique.values(), unique.keys(), loc="lower left", fontsize=8)
            fig.suptitle(f"{item_id}\n{str(scene['acquisition_utc'])[:10]} | NDWI Otsu threshold={threshold:.3f}", fontsize=12, fontweight="bold")
            fig.text(0.5, 0.035, "Candidate boundaries only. Cyan: NDWI > 0; yellow: scene-specific Otsu; magenta: SCL water. No method is selected automatically.", ha="center", fontsize=8)
            pdf.savefig(fig, dpi=150)
            fig.savefig(OUT / f"{safe_name(item_id)}_candidate_QA.png", dpi=130)
            plt.close(fig)
            quality.append({
                "item_id": item_id,
                "acquisition_utc": scene["acquisition_utc"],
                "event_ids": scene.get("event_ids", ""),
                "roles": scene.get("roles", ""),
                "status": "PROCESSED",
                "valid_clear_pixels": int(valid.sum()),
                "valid_fraction_percent": float(100 * valid.mean()),
                "cloud_cirrus_fraction_percent": float(100 * np.isin(scl, (8, 9, 10)).mean()),
                "shadow_fraction_percent": float(100 * (scl == 3).mean()),
                "ndwi_otsu_threshold": float(threshold),
                "line_segments_total": int(line_count),
                "transition_points_total": int(points_in_scene),
                "method_support_json": json.dumps(method_stats, ensure_ascii=False),
            })
            print(f"{scene_i + 1}/{len(scenes)} {str(scene['acquisition_utc'])[:10]}: {line_count} line segments; {points_in_scene} transition points", flush=True)

    lines = pd.DataFrame(line_records)
    points = pd.DataFrame(point_records)
    quality_df = pd.DataFrame(quality)
    transformer = Transformer.from_crs(CRS_EXPECTED, "EPSG:4326", always_xy=True)

    def feature_collection(frame: pd.DataFrame) -> dict:
        features = []
        for record in frame.to_dict("records"):
            geom = record.pop("geometry")
            geom_wgs84 = transform_geometry(transformer.transform, geom)
            properties = {}
            for key, value in record.items():
                if isinstance(value, np.generic):
                    value = value.item()
                if pd.isna(value):
                    value = None
                properties[key] = value
            features.append({"type": "Feature", "geometry": mapping(geom_wgs84), "properties": properties})
        return {"type": "FeatureCollection", "features": features}

    line_geojson = OUT / "s2_candidate_waterlines_WGS84.geojson"
    point_geojson = OUT / "s2_candidate_transition_points_WGS84.geojson"
    if not lines.empty:
        line_geojson.write_text(json.dumps(feature_collection(lines.copy()), ensure_ascii=False), encoding="utf-8")
        if not points.empty:
            point_geojson.write_text(json.dumps(feature_collection(points.copy()), ensure_ascii=False), encoding="utf-8")
    else:
        line_geojson = None
    quality_path = OUT / "s2_candidate_waterline_quality.csv"
    quality_df.to_csv(quality_path, index=False, encoding="utf-8-sig")
    summary = {
        "accepted_scenes_input": int(len(scenes)),
        "processed_scenes": int((quality_df["status"] == "PROCESSED").sum()),
        "scenes_with_missing_or_low_support": int((quality_df["status"] != "PROCESSED").sum()),
        "methods": ["NDWI_zero", "NDWI_Otsu", "SCL_water"],
        "scene_specific_otsu": True,
        "ocean_connectivity": "water components touching the western edge are retained before row-wise eastward water-to-land transition sampling",
        "crs": CRS_EXPECTED,
        "outputs": {"line_geojson_wgs84": str(line_geojson) if line_geojson else None, "point_geojson_wgs84": str(point_geojson) if line_geojson and not points.empty else None, "quality_csv": str(quality_path), "qa_pdf": str(pdf_path)},
        "limitation": "These are candidate optical waterlines for visual and continuity review. They are not accepted shorelines, validated positions, or direct measurements of beach response.",
    }
    (OUT / "s2_candidate_waterline_run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Multi-event Sentinel-2 candidate waterline extraction complete; source reflectance and SCL rasters were read only.")
    print(f"Scenes processed: {summary['processed_scenes']}/{len(scenes)}; candidate line segments: {len(lines)}; transition points: {len(points)}")
    print(f"Line GeoJSON (WGS84): {line_geojson if line_geojson else 'no candidate lines created'}")
    print(f"Quality table: {quality_path}")
    print(f"QA PDF: {pdf_path}")
    print("NDWI and SCL results are alternative candidates; no shoreline method was selected automatically.")


if __name__ == "__main__":
    main()

