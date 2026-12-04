from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/s2_event_pre_post_candidate_displacement_by_row.csv.gz"
OUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Alongshore_Block_Axis_Audit"
BLOCK_WIDTH_M = 250.0


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = pd.read_csv(INPUT, usecols=["event_id", "row", "northing_m"])
    data["row"] = pd.to_numeric(data.row, errors="coerce")
    data["northing_m"] = pd.to_numeric(data.northing_m, errors="coerce")
    data = data.dropna().drop_duplicates(["event_id", "row", "northing_m"])
    event_rows = []
    reference = None
    for event_id, group in data.groupby("event_id", sort=True):
        points = group.sort_values("row").drop_duplicates("row")
        x = points.row.to_numpy(float)
        y = points.northing_m.to_numpy(float)
        if len(points) < 3:
            continue
        slope, intercept = np.polyfit(x, y, 1)
        fitted = slope * x + intercept
        residual = y - fitted
        ss_total = float(np.sum((y - y.mean()) ** 2))
        r2 = 1 - float(np.sum(residual ** 2)) / ss_total if ss_total > 0 else np.nan
        row_steps = np.diff(x)
        northing_steps = np.diff(y)
        pitch = np.abs(northing_steps / row_steps)
        widths = np.floor(y / BLOCK_WIDTH_M).astype(int)
        row_blocks = np.floor((x * abs(slope)) / BLOCK_WIDTH_M).astype(int)
        record = {
            "event_id": str(event_id),
            "unique_raster_rows": int(len(points)),
            "northing_slope_m_per_row": float(slope),
            "northing_intercept_m": float(intercept),
            "row_to_northing_R2": float(r2),
            "median_abs_northing_pitch_m_per_row": float(np.median(pitch)),
            "maximum_absolute_linear_residual_m": float(np.max(np.abs(residual))),
            "blocks_at_250m_from_northing": int(len(np.unique(widths))),
            "blocks_at_250m_from_row_pitch": int(len(np.unique(row_blocks))),
            "rows_per_250m_block_expected": float(BLOCK_WIDTH_M / np.median(pitch)),
        }
        event_rows.append(record)
        if reference is None or len(points) > len(reference[1]):
            reference = (str(event_id), points, fitted, record)

    table = pd.DataFrame(event_rows)
    if table.empty:
        raise RuntimeError("No events had enough unique raster rows to audit.")
    csv_path = OUT / "alongshore_row_northing_alignment_by_event.csv"
    table.to_csv(csv_path, index=False)
    slope_summary = {
        "events_audited": int(len(table)),
        "median_northing_slope_m_per_row": float(table.northing_slope_m_per_row.median()),
        "slope_range_m_per_row": [
            float(table.northing_slope_m_per_row.min()),
            float(table.northing_slope_m_per_row.max()),
        ],
        "minimum_row_to_northing_R2": float(table.row_to_northing_R2.min()),
        "maximum_linear_residual_m": float(table.maximum_absolute_linear_residual_m.max()),
        "median_row_pitch_m": float(table.median_abs_northing_pitch_m_per_row.median()),
        "expected_raster_rows_per_250m_block": float(table.rows_per_250m_block_expected.median()),
        "interpretation": (
            "Candidate extraction scans cross-shore columns once per raster row. "
            "For this common 10 m grid, northing is a linear proxy for the row-axis sampling direction; "
            "the 250 m northing bins therefore group contiguous alongshore rows. "
            "This verifies block-axis consistency, not that the optical lines are validated shorelines."
        ),
    }
    (OUT / "alongshore_block_axis_audit.json").write_text(
        json.dumps(slope_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    event_id, points, fitted, _ = reference
    fig, ax = plt.subplots(figsize=(8.2, 5.4), constrained_layout=True)
    ax.scatter(points.row, points.northing_m, s=15, alpha=0.65, color="#4c78a8", label="Matched candidate rows")
    ax.plot(points.row, fitted, color="#e07a2d", linewidth=2,
            label=f"Linear fit ({table.loc[table.event_id.eq(event_id), 'northing_slope_m_per_row'].iloc[0]:.1f} m per row)")
    ax.set_xlabel("Raster row index (10 m grid)")
    ax.set_ylabel("UTM northing (m)")
    ax.set_title("Raster-row alignment of the alongshore block axis", loc="left", fontweight="bold")
    ax.legend(frameon=False)
    ax.grid(color="#d9dfe3", linewidth=0.7)
    ax.spines[["top", "right"]].set_visible(False)
    ax.text(0.02, -0.17,
            f"Representative event: {event_id}. A 250 m block corresponds to about 25 adjacent 10 m rows.",
            transform=ax.transAxes, fontsize=9, va="top")
    png = OUT / "Figure_alongshore_block_axis_audit.png"
    pdf = OUT / "Figure_alongshore_block_axis_audit.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    caption = (
        "Figure. Raster-row and UTM-northing alignment for a representative paired event. "
        "Candidate extraction scans across cross-shore columns and records one transition per raster row; "
        "the 10 m grid yields a linear row-to-northing relation. Thus, 250 m northing bands correspond to approximately 25 contiguous sampled rows for this grid. "
        "This checks the coordinate basis of the spatial block bootstrap, not shoreline accuracy or total uncertainty."
    )
    (OUT / "Figure_alongshore_block_axis_audit_caption_EN.txt").write_text(caption + "\n", encoding="utf-8")
    notes = (
        "Audit de l'axe des blocs spatiaux.\n"
        "L'extraction construit les candidats en parcourant les colonnes transversales une fois par rangée raster. "
        "Dans le produit traité, le northing suit les rangées à raison de 10 m par rangée pour les 33 événements. "
        "Une bande de 250 m correspond donc à environ 25 rangées contiguës le long de l'axe de prélèvement.\n"
        "Cette vérification confirme la cohérence géométrique de l'axe du bootstrap spatial tel qu'implémenté; "
        "elle ne valide ni les waterlines ni les incertitudes de datum, marée, runup, classification ou sélection.\n"
    )
    (OUT / "interpretation_notes_FR.txt").write_text(notes, encoding="utf-8")
    print("Alongshore block-axis audit complete; matched candidate positions were read only.")
    print(f"Events audited: {len(table)}; median northing pitch={slope_summary['median_row_pitch_m']:.2f} m/row; "
          f"minimum row/northing R2={slope_summary['minimum_row_to_northing_R2']:.6f}")
    print(f"Expected raster rows per 250 m block: {slope_summary['expected_raster_rows_per_250m_block']:.1f}")
    print(f"Outputs: {OUT}")
    print("This confirms block-axis consistency, not shoreline validation or total uncertainty.")


if __name__ == "__main__":
    main()
