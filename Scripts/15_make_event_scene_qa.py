from __future__ import annotations

import csv
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "Results/Tables/Storm_Events/storm_event_pilot_scene_selection.csv"
RAW = ROOT / "Data/Raw/Event_Scenes"
OUT = ROOT / "Results/QC/Event_Scenes/Visual_Review"
ROLES = ("S2_PRE", "S1_PRE", "S2_POST", "S1_POST")
SCL_COLORS = [
    "#202020", "#ff0000", "#8c8c8c", "#7a3db8", "#00a000", "#b68b5a",
    "#1d58d6", "#f1cc5b", "#b9d8ff", "#4fa7ff", "#e9f3ff", "#f4f4f4",
]
SCL_NAMES = [
    "0 No data", "1 Defective", "2 Dark", "3 Shadow", "4 Vegetation", "5 Bare",
    "6 Water", "7 Unclassified", "8 Cloud med.", "9 Cloud high", "10 Cirrus", "11 Snow",
]


def safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s)


def role_records(df: pd.DataFrame) -> dict[str, dict[str, dict]]:
    events: dict[str, dict[str, dict]] = {}
    for _, series in df.iterrows():
        row = series.to_dict()
        tokens = [x.strip() for x in str(row.get("roles", "")).split(";") if x.strip()]
        for token in tokens:
            if ":" not in token:
                continue
            event_id, slot = token.split(":", 1)
            events.setdefault(event_id.strip(), {})[slot.strip()] = row
    return events


def raster(path: Path) -> np.ndarray:
    with rasterio.open(path) as ds:
        if ds.crs is None or ds.transform == rasterio.Affine.identity():
            raise RuntimeError(f"Missing georeferencing: {path}")
        return ds.read(1)


def stretch(channel: np.ndarray, valid: np.ndarray) -> np.ndarray:
    vals = channel[valid & np.isfinite(channel)]
    if not vals.size:
        return np.zeros(channel.shape, dtype=np.float32)
    lo, hi = np.percentile(vals, [2, 98])
    if hi <= lo:
        hi = lo + 1
    out = np.clip((channel.astype(np.float32) - lo) / (hi - lo), 0, 1)
    return np.power(out, 0.9)


def asset_path(row: dict, asset: str) -> Path:
    date = str(row["acquisition_utc"])[:10].replace("-", "")
    return RAW / str(row["sensor"]).upper() / f"{date}_{row['item_id']}_{asset}.tif"


def relative_hours(row: dict, peak: pd.Timestamp) -> float:
    stamp = pd.to_datetime(row["acquisition_utc"], utc=True)
    return (stamp - peak).total_seconds() / 3600


def make_event_page(event_id: str, scene_map: dict[str, dict], pdf: PdfPages) -> tuple[Path, list[dict]]:
    exemplar = next(iter(scene_map.values()))
    event_peak = pd.to_datetime(exemplar["event_peak_utc"], utc=True)
    peak_hs = exemplar.get("event_peak_VHM0_m", "")
    fig, axes = plt.subplots(2, 4, figsize=(13.4, 8.2), constrained_layout=True)
    fig.suptitle(
        f"{event_id} | Peak {event_peak.strftime('%Y-%m-%d %H:%M UTC')} | "
        f"Regional Hs {float(peak_hs):.2f} m" if pd.notna(peak_hs) and str(peak_hs).strip() else
        f"{event_id} | Peak {event_peak.strftime('%Y-%m-%d %H:%M UTC')}",
        fontsize=15, fontweight="bold",
    )
    review_rows: list[dict] = []
    for col, slot in enumerate(ROLES):
        row = scene_map.get(slot)
        sensor = slot.split("_")[0]
        axes[0, col].set_title(slot.replace("_", " "), fontsize=11, fontweight="bold")
        if row is None:
            for ax in axes[:, col]:
                ax.text(0.5, 0.5, "Selected scene unavailable", ha="center", va="center", transform=ax.transAxes)
                ax.set_axis_off()
            continue
        stamp = pd.to_datetime(row["acquisition_utc"], utc=True)
        dt_h = relative_hours(row, event_peak)
        date_label = stamp.strftime("%Y-%m-%d %H:%M UTC")
        item = str(row["item_id"])
        review_rows.append({
            "event_id": event_id, "event_peak_utc": event_peak.isoformat(), "role": slot,
            "sensor": sensor, "acquisition_utc": stamp.isoformat(),
            "hours_from_event_peak": round(dt_h, 2), "item_id": item,
            "visual_decision_ACCEPT_REJECT": "", "cloud_or_shadow_issue": "",
            "coastal_coverage_issue": "", "land_water_boundary_clear": "",
            "SAR_artifact_or_geometry_issue": "", "review_notes": "",
        })
        axes[0, col].set_ylabel(f"{date_label}\nΔt peak: {dt_h:+.1f} h", fontsize=8)
        if sensor == "S2":
            blue = raster(asset_path(row, "B02_10m"))
            green = raster(asset_path(row, "B03_10m"))
            red = raster(asset_path(row, "B04_10m"))
            if blue.shape != green.shape or blue.shape != red.shape:
                raise RuntimeError(f"Band grids differ for {item}.")
            valid = (blue > 0) & (green > 0) & (red > 0)
            rgb = np.dstack([stretch(red, valid), stretch(green, valid), stretch(blue, valid)])
            axes[0, col].imshow(rgb, interpolation="nearest")
            axes[0, col].set_title(f"{slot.replace('_', ' ')} | natural color", fontsize=9)
            scl = raster(asset_path(row, "SCL_20m")).astype(np.int16)
            cmap = ListedColormap(SCL_COLORS)
            norm = BoundaryNorm(np.arange(-0.5, 12.5, 1), cmap.N)
            axes[1, col].imshow(scl, cmap=cmap, norm=norm, interpolation="nearest")
            axes[1, col].set_title("SCL scene classes (20 m)", fontsize=9)
            axes[1, col].set_xlabel("Class colors: 0–11; see guide below", fontsize=7)
        else:
            vv = raster(asset_path(row, "vv"))
            vh = raster(asset_path(row, "vh"))
            vv_valid, vh_valid = vv > 0, vh > 0
            axes[0, col].imshow(np.ma.masked_where(~vv_valid, stretch(vv, vv_valid)), cmap="gray", vmin=0, vmax=1)
            axes[0, col].set_title(f"{slot.replace('_', ' ')} | VV relative stretch", fontsize=9)
            axes[1, col].imshow(np.ma.masked_where(~vh_valid, stretch(vh, vh_valid)), cmap="gray", vmin=0, vmax=1)
            axes[1, col].set_title("VH relative stretch", fontsize=9)
        axes[0, col].set_axis_off()
        axes[1, col].set_axis_off()
    fig.text(
        0.5, 0.035,
        "Visual screening only. Each panel uses its own percentile display stretch; S1 values are not calibrated backscatter. "
        "Sentinel-2 DNs and SCL are shown for inspection and do not imply an accepted shoreline.",
        ha="center", fontsize=8,
    )
    fig.text(0.5, 0.012, "SCL: " + " | ".join(SCL_NAMES), ha="center", fontsize=7)
    pdf.savefig(fig, dpi=160)
    png = OUT / f"{safe_name(event_id)}_scene_QA.png"
    fig.savefig(png, dpi=160)
    plt.close(fig)
    return png, review_rows


def main() -> None:
    if not SELECTION.exists():
        raise SystemExit(f"Pilot selection table not found: {SELECTION}")
    df = pd.read_csv(SELECTION, low_memory=False)
    df = df[df["selected_for_download"].astype(str).str.upper() == "YES"].drop_duplicates("item_id")
    if df.empty:
        raise SystemExit("No selected pilot scenes found.")
    OUT.mkdir(parents=True, exist_ok=True)
    events = role_records(df)
    all_review_rows: list[dict] = []
    with PdfPages(OUT / "Figure_storm_event_scene_visual_QA.pdf") as pdf:
        for event_id in sorted(events):
            _, rows = make_event_page(event_id, events[event_id], pdf)
            all_review_rows.extend(rows)
    review_path = OUT / "event_scene_visual_review_template.csv"
    new_review = pd.DataFrame(all_review_rows)
    if review_path.exists():
        old = pd.read_csv(review_path, dtype=str).fillna("")
        keys = ["event_id", "role", "item_id"]
        decision_cols = [c for c in new_review.columns if c not in keys]
        if all(c in old.columns for c in keys):
            old = old.drop_duplicates(keys).set_index(keys)
            new_indexed = new_review.set_index(keys)
            for col in decision_cols:
                if col in old.columns:
                    prior = old[col].reindex(new_indexed.index)
                    new_indexed[col] = prior.where(prior.astype(str).str.strip() != "", new_indexed[col])
            new_review = new_indexed.reset_index()
    new_review.to_csv(review_path, index=False, encoding="utf-8-sig")
    notes = OUT / "visual_review_guidance_FR.txt"
    notes.write_text(
        "Revue visuelle des scènes pilotes par événement.\n"
        "PDF: une page par événement; colonnes S2/S1 avant et après le pic de houle.\n"
        "S2: composition naturelle B04/B03/B02 et classification SCL. S1: VV/VH affichés avec un étirement local indépendant.\n"
        "Les contrastes sont seulement destinés à la visualisation. Les valeurs S1 ne sont pas calibrées en rétrodiffusion;\n"
        "aucune shoreline n’est extraite ou acceptée dans cette étape.\n"
        "Compléter la décision ACCEPT/REJECT et les champs QA dans le CSV après inspection de chaque page.\n",
        encoding="utf-8",
    )
    print("Storm-event visual QA package created; source rasters were read only.")
    print(f"Events/pages: {len(events)}; selected products: {df['item_id'].nunique()}")
    print(f"PDF: {OUT / 'Figure_storm_event_scene_visual_QA.pdf'}")
    print(f"Review template: {review_path}")
    print(f"PNG pages and guidance: {OUT}")
    print("No scene or shoreline was accepted automatically.")


if __name__ == "__main__":
    main()
