from __future__ import annotations

"""Experimental S1 edge candidates within broad S2-derived search corridors.

The optical consensus is used only to define a spatial search corridor. It is
not treated as shoreline truth. VV and VH remain independent, and corridor
width sensitivity is exported rather than collapsed to one preferred answer.
"""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from scipy import ndimage
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "Data/Raw/Event_Scenes/S1"
REVIEW = ROOT / "Results/QC/Event_Scenes/Visual_Review/event_scene_visual_review_template.csv"
OPTICAL = ROOT / "Results/QC/Event_Scenes/S2_Candidate_Waterlines/Method_Agreement/s2_candidate_method_consensus_30m_positions.csv"
OUT = ROOT / "Results/QC/Event_Scenes/S1_Corridor_Gradient_Candidates"
EXPECTED_CRS = "EPSG:32629"
CORRIDOR_HALF_WIDTHS_M = (100, 200, 400, 800)
MIN_OPTICAL_SCENE_SUPPORT = 5
SIDE_OFFSET_PIXELS = 2
SIDE_WIDTH_PIXELS = 4
MIN_VALID_SIDE_PIXELS = 3
MAX_GAP_ROWS = 2
MIN_SEGMENT_ROWS = 8


def safe(value: object) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value))


def stretch(a: np.ndarray, valid: np.ndarray) -> np.ndarray:
    z = a[valid & np.isfinite(a)]
    if z.size == 0:
        return np.zeros(a.shape, dtype=np.float32)
    lo, hi = np.percentile(z, [2, 98])
    if hi <= lo:
        hi = lo + 1
    return np.clip((a - lo) / (hi - lo), 0, 1)


def make_reference() -> dict[float, dict[str, float]]:
    d = pd.read_csv(OPTICAL, low_memory=False)
    needed = {"northing_utm29_m", "easting_utm29_m", "item_id"}
    if not needed.issubset(d.columns):
        raise SystemExit(f"Optical consensus is missing columns: {sorted(needed - set(d.columns))}")
    d = d.dropna(subset=["northing_utm29_m", "easting_utm29_m", "item_id"]).copy()
    # Use 10-m scan-line coordinates, with independent optical products counted once.
    d["northing_key"] = (d["northing_utm29_m"].astype(float) / 10.0).round() * 10.0
    g = d.groupby("northing_key", sort=True).agg(
        easting_median=("easting_utm29_m", "median"),
        easting_mad=("easting_utm29_m", lambda x: float(np.median(np.abs(np.asarray(x) - np.median(x))))),
        scene_support=("item_id", "nunique"),
    )
    g = g[g.scene_support >= MIN_OPTICAL_SCENE_SUPPORT]
    if g.empty:
        raise SystemExit("No optical reference scan lines meet the minimum scene support.")
    return {float(k): {"easting": float(v.easting_median), "mad": float(v.easting_mad), "support": int(v.scene_support)} for k, v in g.iterrows()}


def closest_reference(northing: float, reference: dict[float, dict[str, float]]) -> tuple[dict[str, float] | None, float]:
    keys = np.fromiter(reference.keys(), dtype=float)
    idx = int(np.argmin(np.abs(keys - northing)))
    gap = float(abs(keys[idx] - northing))
    if gap > 5.1:
        return None, gap
    return reference[float(keys[idx])], gap


def edge_at_row(
    row: np.ndarray,
    valid: np.ndarray,
    transform: rasterio.Affine,
    row_index: int,
    ref_easting: float,
    half_width_m: int,
) -> dict[str, float] | None:
    """Choose the strongest eastward increase within the specified corridor."""
    pixel = abs(float(transform.a))
    if pixel <= 0:
        return None
    col_left = max(0, int(np.floor((ref_easting - half_width_m - transform.c) / transform.a)))
    col_right = min(len(row) - 1, int(np.ceil((ref_easting + half_width_m - transform.c) / transform.a)))
    # A boundary at col has water-side samples west and land-side samples east.
    offsets_left = np.arange(SIDE_OFFSET_PIXELS + 1, SIDE_OFFSET_PIXELS + SIDE_WIDTH_PIXELS + 1)
    offsets_right = offsets_left
    first_valid_boundary = max(col_left, int(offsets_left.max()))
    last_valid_boundary = min(col_right, len(row) - 1 - int(offsets_right.max()))
    if last_valid_boundary < first_valid_boundary:
        return None
    cols = np.arange(first_valid_boundary, last_valid_boundary + 1, dtype=np.int32)
    left_idx = cols[:, None] - offsets_left[None, :]
    right_idx = cols[:, None] + offsets_right[None, :]
    usable = valid[left_idx].all(axis=1) & valid[right_idx].all(axis=1)
    if not usable.any():
        return None
    # Source-value contrast; the data are not calibrated to sigma0/gamma0.
    contrast = row[right_idx].mean(axis=1) - row[left_idx].mean(axis=1)
    contrast[~usable] = -np.inf
    best = int(np.argmax(contrast))
    score, col = float(contrast[best]), int(cols[best])
    separated = usable & (np.abs(cols - col) * pixel >= 50)
    second = float(np.max(contrast[separated])) if separated.any() else np.nan
    x, y = transform * (col + 0.5, row_index + 0.5)
    edge_x = float(x)
    return {
        "easting_utm29_m": edge_x,
        "northing_utm29_m": float(y),
        "source_contrast": score,
        "second_peak_contrast_50m": float(second),
        "peak_margin": float(score - second) if np.isfinite(second) else np.nan,
        "offset_from_optical_m": edge_x - ref_easting,
        "column": int(col),
    }


def segment_rows(points: list[dict[str, float]]) -> list[list[dict[str, float]]]:
    out: list[list[dict[str, float]]] = []
    cur: list[dict[str, float]] = []
    for p in points:
        row = int(p["row"])
        if cur and row - int(cur[-1]["row"]) > MAX_GAP_ROWS + 1:
            if len(cur) >= MIN_SEGMENT_ROWS:
                out.append(cur)
            cur = []
        cur.append(p)
    if len(cur) >= MIN_SEGMENT_ROWS:
        out.append(cur)
    return out


def main() -> None:
    if not REVIEW.exists() or not OPTICAL.exists():
        raise SystemExit("Need reviewed S1 scene roles and the S2 method-agreement consensus first.")
    review = pd.read_csv(REVIEW, low_memory=False)
    s1 = review[(review.sensor.astype(str).str.upper() == "S1") &
                (review.visual_decision_ACCEPT_REJECT.astype(str).str.upper() == "ACCEPT")].copy()
    if s1.empty:
        raise SystemExit("No visually accepted S1 scene roles found.")
    reference = make_reference()
    OUT.mkdir(parents=True, exist_ok=True)
    all_candidates: list[dict[str, object]] = []
    summaries: list[dict[str, object]] = []
    pdf = OUT / "Figure_S1_corridor_gradient_candidate_QA.pdf"
    with PdfPages(pdf) as pages:
        for scene_i, meta in s1.sort_values("acquisition_utc").reset_index(drop=True).iterrows():
            item = str(meta.item_id)
            date = pd.to_datetime(meta.acquisition_utc, utc=True).strftime("%Y%m%d")
            arrays: dict[str, np.ndarray] = {}
            valids: dict[str, np.ndarray] = {}
            transform = None
            shape = None
            for pol in ("VV", "VH"):
                path = RAW / f"{date}_{item}_{pol.lower()}.tif"
                if not path.exists():
                    raise SystemExit(f"Missing reviewed S1 asset: {path}")
                with rasterio.open(path) as ds:
                    if ds.crs is None or ds.crs.to_string() != EXPECTED_CRS:
                        raise SystemExit(f"Unexpected CRS: {path}: {ds.crs}")
                    raw = ds.read(1).astype(np.float32)
                    ok = np.isfinite(raw) & (raw > 0)
                    if ds.nodata is not None:
                        ok &= raw != ds.nodata
                    if transform is None:
                        transform, shape = ds.transform, ds.shape
                    elif ds.transform != transform or ds.shape != shape:
                        raise SystemExit(f"VV/VH grid mismatch in {item}")
                    values = np.full(raw.shape, np.nan, dtype=np.float32)
                    values[ok] = (10.0 * np.log10(np.maximum(raw[ok], 1.0))).astype(np.float32)
                    # Remove isolated speckle at the image scale while preserving rows.
                    arrays[pol] = ndimage.median_filter(np.nan_to_num(values, nan=-9999.0), size=(1, 3))
                    valids[pol] = ok

            assert transform is not None and shape is not None
            fig, axes = plt.subplots(1, 2, figsize=(14, 7), constrained_layout=True)
            extent = [transform.c, transform.c + transform.a * shape[1], transform.f + transform.e * shape[0], transform.f]
            colors = {100: "#e45756", 200: "#f2a541", 400: "#4c78a8", 800: "#54a24b"}
            pol_positions: dict[str, dict[int, list[dict[str, float]]]] = {}
            for ax, pol in zip(axes, ("VV", "VH")):
                display = arrays[pol].copy()
                display[~valids[pol]] = np.nan
                ax.imshow(stretch(display, valids[pol]), extent=extent, origin="upper", cmap="gray", vmin=0, vmax=1, interpolation="nearest")
                pol_positions[pol] = {}
                for width in CORRIDOR_HALF_WIDTHS_M:
                    pts: list[dict[str, float]] = []
                    for row_idx in range(shape[0]):
                        _, y = transform * (0.5, row_idx + 0.5)
                        ref, ygap = closest_reference(float(y), reference)
                        if ref is None:
                            continue
                        result = edge_at_row(arrays[pol][row_idx], valids[pol][row_idx], transform, row_idx, ref["easting"], width)
                        if result is None:
                            continue
                        result.update({
                            "item_id": item,
                            "acquisition_utc": str(meta.acquisition_utc),
                            "event_id": str(meta.event_id),
                            "event_role": str(meta.role),
                            "polarization": pol,
                            "corridor_half_width_m": width,
                            "row": row_idx,
                            "optical_scene_support": ref["support"],
                            "optical_position_MAD_m": ref["mad"],
                            "optical_northing_match_gap_m": ygap,
                            "candidate_status": "experimental_edge_candidate_not_validated",
                        })
                        pts.append(result)
                        all_candidates.append(result.copy())
                    pol_positions[pol][width] = pts
                    summaries.append({
                        "item_id": item, "acquisition_utc": str(meta.acquisition_utc),
                        "event_id": str(meta.event_id), "event_role": str(meta.role),
                        "polarization": pol, "corridor_half_width_m": width,
                        "optical_reference_rows": int(sum(1 for r in range(shape[0]) if closest_reference(float((transform * (0.5, r + 0.5))[1]), reference)[0] is not None)),
                        "candidate_rows": len(pts),
                        "row_coverage_fraction": len(pts) / max(shape[0], 1),
                        "median_offset_from_optical_m": float(np.median([p["offset_from_optical_m"] for p in pts])) if pts else np.nan,
                        "median_abs_offset_from_optical_m": float(np.median(np.abs([p["offset_from_optical_m"] for p in pts]))) if pts else np.nan,
                        "median_source_contrast": float(np.median([p["source_contrast"] for p in pts])) if pts else np.nan,
                        "median_peak_margin": float(np.nanmedian([p["peak_margin"] for p in pts])) if pts else np.nan,
                    })
                    for seg in segment_rows(pts):
                        ax.plot([p["easting_utm29_m"] for p in seg], [p["northing_utm29_m"] for p in seg], color=colors[width], lw=1.1, label=f"±{width} m" if len(pol_positions[pol][width]) else None)
                ax.set_title(f"Sentinel-1 {pol}: constrained gradient candidates")
                ax.set_xlabel("Easting (m)")
                ax.set_ylabel("Northing (m)")
                ax.legend(loc="lower left", fontsize=8, ncol=2, framealpha=.9)
            fig.suptitle(f"{item}\n{str(meta.acquisition_utc)[:19]} UTC | {meta.event_id} {meta.role}", fontsize=11, fontweight="bold")
            fig.text(.5, .01, "Broad S2 multi-scene median defines a search corridor only; radar candidates are not calibrated or validated waterlines.", ha="center", fontsize=8)
            pages.savefig(fig, dpi=150)
            fig.savefig(OUT / f"{safe(item)}_corridor_gradient_QA.png", dpi=130)
            plt.close(fig)
            print(f"{scene_i + 1}/{len(s1)} {str(meta.acquisition_utc)[:10]} {meta.event_id} {meta.role}: VV/VH x {len(CORRIDOR_HALF_WIDTHS_M)} bands", flush=True)

    candidates = pd.DataFrame(all_candidates)
    candidate_path = OUT / "s1_corridor_gradient_candidates_UTM29N.csv.gz"
    candidates.to_csv(candidate_path, index=False, compression="gzip")
    summary = pd.DataFrame(summaries)
    summary_path = OUT / "s1_corridor_gradient_scene_summary.csv"
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")
    metadata = {
        "accepted_s1_scene_roles": int(len(s1)),
        "optical_reference_scanlines": int(len(reference)),
        "minimum_optical_scene_support_per_scanline": MIN_OPTICAL_SCENE_SUPPORT,
        "corridor_half_widths_m": list(CORRIDOR_HALF_WIDTHS_M),
        "method": "strongest eastward source-intensity increase within each S2-derived broad search band; VV and VH separately; 1x3 median filter; 4-pixel cross-shore side windows",
        "interpretation": "The S2 multi-scene median is only a search prior. This procedure does not validate the SAR boundary, calibrate backscatter, correct tide/runup, or estimate storm causality.",
        "outputs": {"candidates": str(candidate_path), "summary": str(summary_path), "qa_pdf": str(pdf)},
    }
    (OUT / "s1_corridor_gradient_run_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    (OUT / "interpretation_limits_FR.txt").write_text(
        "Les limites SAR sont expérimentales. La médiane multi-scène Sentinel-2 définit uniquement une bande de recherche et n'est pas une vérité de terrain. Le candidat est le contraste d'intensité source le plus élevé, orienté vers une hausse vers l'est; les fichiers ne sont pas calibrés ici en sigma0/gamma0. VV et VH sont traités séparément. Les largeurs de bande sont une analyse de sensibilité et aucune ne constitue une ligne de rivage validée. Les écarts de marée, de vent, d'incidence radar, de géolocalisation, de runup et la réponse de la plage ne sont pas corrigés. Ne pas interpréter les différences pré/post comme un effet causal de tempête.\n",
        encoding="utf-8",
    )
    print("Experimental S1 corridor-gradient extraction complete; source imagery was read only.")
    print(f"Scene roles: {len(s1)}; candidate rows: {len(candidates):,}; half-widths: {', '.join(map(str, CORRIDOR_HALF_WIDTHS_M))} m")
    print(f"Candidates: {candidate_path}")
    print(f"Summary: {summary_path}")
    print(f"QA PDF: {pdf}")
    print("These are method-development candidates only, not validated shorelines or storm-response estimates.")


if __name__ == "__main__":
    main()
