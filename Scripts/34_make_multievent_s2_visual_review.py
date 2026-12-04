"""Create scene-level RGB/SCL QA pages for the expanded S2 event cohort.

The script computes scene-support summaries and prepares a human review table.
It never accepts a scene or a waterline automatically.
"""
from pathlib import Path
import re
import numpy as np
import pandas as pd
import rasterio
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import BoundaryNorm, ListedColormap

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "Data/Manifests/s2_multievent_6h_3d_download_selection.csv"
RAW = ROOT / "Data/Raw/Event_Scenes/S2"
OUT = ROOT / "Results/QC/Event_Scenes/MultiEvent_S2_Visual_Review"
SCL_COLORS = [
    "#202020", "#ff0000", "#858585", "#8a48bd", "#258b45", "#b79b77",
    "#1762c4", "#f0ca52", "#a8d3f2", "#378ed6", "#dedbf4", "#f5f5f5",
]
SCL_NAMES = ["0 No data", "1 Defective", "2 Dark", "3 Shadow", "4 Vegetation", "5 Bare",
             "6 Water", "7 Unclassified", "8 Cloud med.", "9 Cloud high", "10 Cirrus", "11 Snow"]


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


def read(path: Path) -> tuple[np.ndarray, list[float], np.ndarray]:
    with rasterio.open(path) as src:
        if src.count != 1 or src.crs is None or src.transform == rasterio.Affine.identity():
            raise RuntimeError(f"Invalid single-band/georeferenced raster: {path}")
        a = src.read(1, masked=True)
        return np.asarray(a.filled(np.nan)), [src.bounds.left, src.bounds.right, src.bounds.bottom, src.bounds.top], np.ma.getmaskarray(a)


def stretch(a: np.ndarray, valid: np.ndarray) -> np.ndarray:
    vals = a[valid & np.isfinite(a)]
    if vals.size == 0:
        return np.zeros(a.shape, dtype=np.float32)
    lo, hi = np.nanpercentile(vals, [2, 98])
    if hi <= lo:
        hi = lo + 1
    return np.power(np.clip((a.astype(np.float32) - lo) / (hi - lo), 0, 1), 0.9)


def water_land_edge_count(scl: np.ndarray) -> int:
    water = scl == 6
    land = np.isin(scl, [2, 4, 5])
    horiz = (water[:, :-1] & land[:, 1:]) | (land[:, :-1] & water[:, 1:])
    vert = (water[:-1, :] & land[1:, :]) | (land[:-1, :] & water[1:, :])
    return int(horiz.sum() + vert.sum())


def main() -> None:
    if not SELECTION.exists():
        raise SystemExit(f"Selection file not found: {SELECTION}")
    selection = pd.read_csv(SELECTION, low_memory=False)
    selection = selection.loc[selection["sensor"].astype(str).str.upper().eq("S2")].copy()
    selection["event_role"] = selection["event_id"].astype(str) + ":" + selection["role"].astype(str)
    products = selection.groupby("item_id", as_index=False).agg(
        acquisition_utc=("acquisition_utc", "first"),
        event_ids=("event_id", lambda x: ";".join(sorted(set(map(str, x))))),
        roles=("event_role", lambda x: ";".join(sorted(set(map(str, x))))),
        cloud_percent_tile=("cloud_percent", "first"),
    ).sort_values(["acquisition_utc", "item_id"])
    OUT.mkdir(parents=True, exist_ok=True)
    metrics = []
    missing = []
    review_rows = []
    pdf_path = OUT / "Figure_multievent_S2_scene_visual_QA.pdf"
    with PdfPages(pdf_path) as pdf:
        for i, product in enumerate(products.to_dict("records"), start=1):
            item = str(product["item_id"])
            date = str(product["acquisition_utc"])[:10].replace("-", "")
            paths = {asset: RAW / f"{date}_{item}_{asset}.tif" for asset in ("B02_10m", "B03_10m", "B04_10m", "SCL_20m")}
            absent = [str(p) for p in paths.values() if not p.exists()]
            if absent:
                missing.append({"item_id": item, "acquisition_utc": product["acquisition_utc"], "missing_assets": ";".join(absent)})
                continue
            blue, ext_b, mask_b = read(paths["B02_10m"])
            green, ext_g, mask_g = read(paths["B03_10m"])
            red, ext_r, mask_r = read(paths["B04_10m"])
            scl, ext_s, mask_s = read(paths["SCL_20m"])
            if blue.shape != green.shape or blue.shape != red.shape or ext_b != ext_g or ext_b != ext_r:
                raise RuntimeError(f"RGB grid mismatch for {item}")
            rgb_valid = ~(mask_b | mask_g | mask_r) & np.isfinite(blue) & np.isfinite(green) & np.isfinite(red)
            rgb_valid &= (blue > 0) & (green > 0) & (red > 0)
            rgb = np.dstack([stretch(red, rgb_valid), stretch(green, rgb_valid), stretch(blue, rgb_valid)])
            scl_valid = ~mask_s & np.isfinite(scl)
            scl_i = np.where(scl_valid, np.rint(scl), -1).astype(np.int16)
            vals, counts = np.unique(scl_i[scl_valid], return_counts=True)
            class_counts = {int(v): int(c) for v, c in zip(vals, counts)}
            total = int(scl_valid.sum())
            pct = lambda classes: 100.0 * sum(class_counts.get(c, 0) for c in classes) / total if total else np.nan
            clear = pct([2, 4, 5, 6])
            water = pct([6])
            cloud = pct([8, 9, 10])
            shadow = pct([3])
            no_data = 100.0 - 100.0 * total / scl.size if scl.size else np.nan
            edge_count = water_land_edge_count(scl_i)
            metrics.append({
                "item_id": item, "acquisition_utc": product["acquisition_utc"], "event_ids": product["event_ids"],
                "roles": product["roles"], "cloud_percent_tile": product["cloud_percent_tile"],
                "rgb_valid_fraction_percent": 100.0 * rgb_valid.mean(), "scl_clear_classes_2_4_5_6_percent": clear,
                "scl_water_class_6_percent": water, "scl_cloud_cirrus_8_9_10_percent": cloud,
                "scl_shadow_class_3_percent": shadow, "scl_no_data_percent": no_data,
                "scl_water_land_adjacencies_20m": edge_count,
            })
            fig, ax = plt.subplots(1, 2, figsize=(12.2, 6.3), constrained_layout=True)
            tile = pd.to_numeric(pd.Series([product["cloud_percent_tile"]]), errors="coerce").iloc[0]
            tile_text = f"{tile:.1f}%" if pd.notna(tile) else "not reported"
            fig.suptitle(f"{item}\n{str(product['acquisition_utc'])[:10]} | tile cloud: {tile_text} | roles: {product['roles']}", fontsize=10, fontweight="bold")
            ax[0].imshow(rgb, extent=ext_b, origin="upper", interpolation="nearest")
            ax[0].set_title("Natural colour (B04/B03/B02; scene-wise display stretch)")
            cmap = ListedColormap(SCL_COLORS)
            norm = BoundaryNorm(np.arange(-0.5, 12.5, 1), cmap.N)
            show_scl = np.ma.masked_where(~scl_valid, scl_i)
            ax[1].imshow(show_scl, extent=ext_s, origin="upper", cmap=cmap, norm=norm, interpolation="nearest")
            ax[1].set_title("Scene Classification Layer (20 m)")
            for a in ax:
                a.set_xlabel("Easting (m)")
                a.set_ylabel("Northing (m)")
            legend_a = "SCL: 0 No data | 1 Defective | 2 Dark | 3 Shadow | 4 Vegetation | 5 Bare"
            legend_b = "6 Water | 7 Unclassified | 8 Medium cloud | 9 High cloud | 10 Cirrus | 11 Snow"
            fig.text(0.5, 0.075, f"SCL clear (2,4,5,6): {clear:.1f}% | water (6): {water:.1f}% | cloud/cirrus (8–10): {cloud:.1f}% | shadow (3): {shadow:.1f}%", ha="center", fontsize=8)
            fig.text(0.5, 0.045, legend_a, ha="center", fontsize=7)
            fig.text(0.5, 0.02, legend_b, ha="center", fontsize=7)
            # Screening PDF only: lower rasterization DPI keeps 234 pages light
            # while preserving readable labels and the small coastal footprint.
            pdf.savefig(fig, dpi=80)
            plt.close(fig)
            review_rows.append({
                **metrics[-1],
                "visual_decision_ACCEPT_REJECT": "",
                "coastal_coverage_issue": "",
                "land_water_boundary_clear": "",
                "review_notes": "",
                "visual_review_date": "",
            })
            if i % 25 == 0:
                print(f"Prepared scene QA pages: {i}/{len(products)}")

    summary = pd.DataFrame(metrics)
    summary_path = OUT / "multievent_s2_local_scene_support.csv"
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")
    review = pd.DataFrame(review_rows)
    review_path = OUT / "multievent_s2_visual_review_template.csv"
    if review_path.exists() and not review.empty:
        old = pd.read_csv(review_path, dtype=str).fillna("")
        if "item_id" in old:
            old = old.drop_duplicates("item_id").set_index("item_id")
            current = review.set_index("item_id")
            decision_cols = ["visual_decision_ACCEPT_REJECT", "coastal_coverage_issue", "land_water_boundary_clear", "review_notes", "visual_review_date"]
            for col in decision_cols:
                if col in old:
                    prior = old[col].reindex(current.index)
                    current[col] = prior.where(prior.astype(str).str.strip() != "", current[col])
            review = current.reset_index()
    review.to_csv(review_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(missing).to_csv(OUT / "multievent_s2_missing_assets.csv", index=False, encoding="utf-8-sig")
    print("Multi-event Sentinel-2 visual QA package created; input rasters were read only.")
    print(f"Scenes/pages: {len(metrics)}/{len(products)}; missing products/assets: {len(missing)}")
    print(f"QA PDF: {pdf_path}")
    print(f"Local SCL support table: {summary_path}")
    print(f"Review template: {review_path}")
    print("No scene or waterline was automatically accepted.")


if __name__ == "__main__":
    main()
