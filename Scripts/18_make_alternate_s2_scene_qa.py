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

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "Results/Tables/Storm_Events/storm_event_s2_expanded_download_selection.csv"
RAW = ROOT / "Data/Raw/Event_Scenes/S2"
OUT = ROOT / "Results/QC/Event_Scenes/Expanded_S2_Visual_Review"
SCL_COLORS = [
    "#202020", "#ff0000", "#8c8c8c", "#7a3db8", "#00a000", "#b68b5a",
    "#1d58d6", "#f1cc5b", "#b9d8ff", "#4fa7ff", "#e9f3ff", "#f4f4f4",
]
SCL_NAMES = ["0 No data", "1 Defective", "2 Dark", "3 Shadow", "4 Vegetation", "5 Bare", "6 Water", "7 Unclassified", "8 Cloud med.", "9 Cloud high", "10 Cirrus", "11 Snow"]


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


def read(path: Path) -> tuple[np.ndarray, list[float]]:
    with rasterio.open(path) as ds:
        if ds.crs is None or ds.transform == rasterio.Affine.identity():
            raise RuntimeError(f"Missing georeferencing: {path}")
        return ds.read(1), [ds.bounds.left, ds.bounds.right, ds.bounds.bottom, ds.bounds.top]


def stretch(a: np.ndarray, valid: np.ndarray) -> np.ndarray:
    values = a[valid & np.isfinite(a)]
    if values.size == 0:
        return np.zeros(a.shape, dtype=np.float32)
    lo, hi = np.percentile(values, [2, 98])
    if hi <= lo:
        hi = lo + 1
    return np.power(np.clip((a.astype(np.float32) - lo) / (hi - lo), 0, 1), 0.9)


def main() -> None:
    if not SELECTION.exists():
        raise SystemExit(f"Expanded selection is missing: {SELECTION}")
    selection = pd.read_csv(SELECTION, low_memory=False)
    if "alternate_candidate_in_14d" not in selection:
        raise SystemExit("Expanded selection lacks alternate_candidate_in_14d.")
    alternate = selection[
        (selection["sensor"].astype(str).str.upper() == "S2")
        & (selection["alternate_candidate_in_14d"].astype(str).str.lower() == "true")
        & (selection["selected_for_download"].astype(str).str.upper() == "YES")
    ].drop_duplicates("item_id")
    if alternate.empty:
        raise SystemExit("No alternate Sentinel-2 products are selected.")
    OUT.mkdir(parents=True, exist_ok=True)
    pages: list[dict] = []
    review_rows: list[dict] = []
    missing: list[dict] = []
    with PdfPages(OUT / "Figure_alternate_S2_event_scene_QA.pdf") as pdf:
        for _, product in alternate.sort_values("acquisition_utc").iterrows():
            date = str(product["acquisition_utc"])[:10].replace("-", "")
            item = str(product["item_id"])
            paths = {asset: RAW / f"{date}_{item}_{asset}.tif" for asset in ("B02_10m", "B03_10m", "B04_10m", "SCL_20m")}
            absent = [str(path) for path in paths.values() if not path.exists()]
            if absent:
                missing.append({"item_id": item, "acquisition_utc": product["acquisition_utc"], "missing_assets": ";".join(absent)})
                continue
            blue, blue_extent = read(paths["B02_10m"])
            green, green_extent = read(paths["B03_10m"])
            red, red_extent = read(paths["B04_10m"])
            scl, scl_extent = read(paths["SCL_20m"])
            if blue.shape != green.shape or blue.shape != red.shape or blue_extent != green_extent or blue_extent != red_extent:
                raise RuntimeError(f"RGB grids do not match for {item}.")
            valid_rgb = (blue > 0) & (green > 0) & (red > 0)
            rgb = np.dstack([stretch(red, valid_rgb), stretch(green, valid_rgb), stretch(blue, valid_rgb)])
            vals, counts = np.unique(scl, return_counts=True)
            counts_by_class = {int(v): int(c) for v, c in zip(vals, counts)}
            total = int(scl.size)
            clear_pct = 100.0 * sum(counts_by_class.get(c, 0) for c in (2, 4, 5, 6)) / total if total else np.nan
            cloud_pct = 100.0 * sum(counts_by_class.get(c, 0) for c in (8, 9, 10)) / total if total else np.nan
            shadow_pct = 100.0 * counts_by_class.get(3, 0) / total if total else np.nan
            tile_cloud = pd.to_numeric(pd.Series([product.get("cloud_percent")]), errors="coerce").iloc[0]
            contexts = str(product.get("roles", ""))
            fig, axes = plt.subplots(1, 2, figsize=(13.4, 7.4), constrained_layout=True)
            cloud_label = f"{float(tile_cloud):.1f}%" if pd.notna(tile_cloud) else "not reported"
            fig.suptitle(f"{item}\n{date[:4]}-{date[4:6]}-{date[6:8]} | tile cloud={cloud_label}", fontsize=13, fontweight="bold")
            axes[0].imshow(rgb, extent=blue_extent, origin="upper", interpolation="nearest")
            axes[0].set_title("Sentinel-2 natural color (B04/B03/B02)")
            axes[1].imshow(scl, extent=scl_extent, origin="upper", cmap=ListedColormap(SCL_COLORS),
                           norm=BoundaryNorm(np.arange(-0.5, 12.5, 1), 12), interpolation="nearest")
            axes[1].set_title("Scene Classification Layer (20 m)")
            for ax in axes:
                ax.set_xlabel("Easting (m)")
                ax.set_ylabel("Northing (m)")
            fig.text(0.5, 0.07, f"Event-role context: {contexts or 'not assigned'}", ha="center", fontsize=8)
            fig.text(0.5, 0.035, f"SCL clear classes (2, 4, 5, 6): {clear_pct:.1f}% | cloud/cirrus (8–10): {cloud_pct:.1f}% | shadow (3): {shadow_pct:.1f}%", ha="center", fontsize=8)
            fig.text(0.5, 0.012, "Visual screening only. Tile cloud is a catalogue attribute; local SCL and coastal-boundary inspection determine scene usability.", ha="center", fontsize=7)
            pdf.savefig(fig, dpi=150)
            png_path = OUT / f"{safe_name(item)}_QA.png"
            fig.savefig(png_path, dpi=150)
            plt.close(fig)
            page = {"item_id": item, "acquisition_utc": product["acquisition_utc"], "event_ids": product.get("event_ids", ""), "roles": contexts, "cloud_percent_tile": tile_cloud, "scl_clear_fraction_percent": clear_pct, "scl_cloud_cirrus_fraction_percent": cloud_pct, "scl_shadow_fraction_percent": shadow_pct, "qa_png": str(png_path)}
            pages.append(page)
            review_rows.append({
                **{k: page[k] for k in ("item_id", "acquisition_utc", "event_ids", "roles", "cloud_percent_tile", "scl_clear_fraction_percent", "scl_cloud_cirrus_fraction_percent", "scl_shadow_fraction_percent")},
                "visual_decision_ACCEPT_REJECT": "",
                "coastal_coverage_issue": "",
                "land_water_boundary_clear": "",
                "review_notes": "",
                "visual_review_date": "",
            })
    review = pd.DataFrame(review_rows)
    review_path = OUT / "alternate_s2_visual_review_template.csv"
    if review_path.exists():
        old = pd.read_csv(review_path, dtype=str).fillna("")
        if "item_id" in old:
            old = old.drop_duplicates("item_id").set_index("item_id")
            current = review.set_index("item_id")
            for col in ("visual_decision_ACCEPT_REJECT", "coastal_coverage_issue", "land_water_boundary_clear", "review_notes", "visual_review_date"):
                if col in old:
                    current[col] = old[col].reindex(current.index).where(old[col].reindex(current.index).fillna("") != "", current[col])
            review = current.reset_index()
    review.to_csv(review_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(missing).to_csv(OUT / "alternate_s2_missing_assets.csv", index=False, encoding="utf-8-sig")
    print("Alternate-scene Sentinel-2 QA package created; source rasters were read only.")
    print(f"Scenes/pages: {len(pages)}; products with missing assets: {len(missing)}")
    print(f"PDF: {OUT / 'Figure_alternate_S2_event_scene_QA.pdf'}")
    print(f"Review template: {review_path}")
    print("No scene or shoreline was automatically accepted.")


if __name__ == "__main__":
    main()
