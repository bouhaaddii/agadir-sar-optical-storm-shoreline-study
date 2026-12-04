from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PAIR_FILE = ROOT / "Data/Manifests/sar_optical_nearest_pairs.csv"
OUT = ROOT / "Results/QC/Sensor_Pairs"


def main() -> None:
    if not PAIR_FILE.exists():
        raise SystemExit("Run Scripts/04_pair_sensor_scenes.py first.")

    pairs = pd.read_csv(PAIR_FILE)
    needed = {
        "site_id", "sentinel1_id", "sentinel1_utc", "sentinel2_id",
        "sentinel2_utc", "absolute_time_gap_hours", "s2_cloud_percent",
    }
    missing = sorted(needed - set(pairs.columns))
    if missing:
        raise SystemExit(f"Pair CSV is missing columns: {', '.join(missing)}")

    pairs["s1_time"] = pd.to_datetime(pairs["sentinel1_utc"], utc=True, errors="coerce")
    pairs["s2_time"] = pd.to_datetime(pairs["sentinel2_utc"], utc=True, errors="coerce")
    pairs["gap_h"] = pd.to_numeric(pairs["absolute_time_gap_hours"], errors="coerce")
    pairs["s2_cloud_percent"] = pd.to_numeric(pairs["s2_cloud_percent"], errors="coerce")
    pairs["same_utc_date"] = pairs["s1_time"].dt.date == pairs["s2_time"].dt.date
    pairs["pair_date"] = pairs["s1_time"].dt.strftime("%Y-%m-%d")
    pairs["year"] = pairs["s1_time"].dt.year
    pairs = pairs.dropna(subset=["s1_time", "s2_time", "gap_h"]).copy()
    if pairs.empty:
        raise SystemExit("No valid pair timestamps were found.")

    OUT.mkdir(parents=True, exist_ok=True)
    threshold_rows = []
    for limit in (3, 6, 12, 24):
        q = pairs[pairs["gap_h"] <= limit]
        threshold_rows.append({
            "maximum_gap_hours": limit,
            "pair_rows": int(len(q)),
            "same_utc_date_rows": int(q["same_utc_date"].sum()),
            "distinct_pair_dates": int(q["pair_date"].nunique()),
            "distinct_sentinel1_items": int(q["sentinel1_id"].nunique()),
            "distinct_sentinel2_items": int(q["sentinel2_id"].nunique()),
            "s2_tile_cloud_le_20_percent": int((q["s2_cloud_percent"] <= 20).sum()),
            "s2_tile_cloud_le_40_percent": int((q["s2_cloud_percent"] <= 40).sum()),
            "s2_tile_cloud_le_60_percent": int((q["s2_cloud_percent"] <= 60).sum()),
            "median_gap_hours": float(q["gap_h"].median()) if len(q) else None,
            "median_s2_tile_cloud_percent": float(q["s2_cloud_percent"].median()) if len(q) else None,
        })
    pd.DataFrame(threshold_rows).to_csv(
        OUT / "pair_support_by_time_window.csv", index=False, encoding="utf-8-sig"
    )

    six_hour = pairs[pairs["gap_h"] <= 6].copy()
    annual = []
    for year, group in six_hour.groupby("year", sort=True):
        annual.append({
            "year": int(year),
            "pair_rows_le_6h": int(len(group)),
            "same_date_pairs": int(group["same_utc_date"].sum()),
            "distinct_sentinel1_items": int(group["sentinel1_id"].nunique()),
            "distinct_sentinel2_items": int(group["sentinel2_id"].nunique()),
            "s2_tile_cloud_le_20_percent": int((group["s2_cloud_percent"] <= 20).sum()),
            "s2_tile_cloud_le_40_percent": int((group["s2_cloud_percent"] <= 40).sum()),
            "median_gap_hours": float(group["gap_h"].median()),
        })
    pd.DataFrame(annual).to_csv(
        OUT / "pair_support_le_6h_by_year.csv", index=False, encoding="utf-8-sig"
    )

    six_hour["tile_cloud_review_priority"] = six_hour["s2_cloud_percent"].map(
        lambda x: "Prioritize local SCL/visual QA (tile cloud <=40%)"
        if pd.notna(x) and x <= 40
        else "Keep only if local SCL/visual QA supports it"
    )
    six_hour["selected_for_download"] = "NO"
    six_hour["interpretation"] = (
        "Candidate only; same-day does not mean simultaneous, and tile cloud is not local pixel QA."
    )
    six_hour = six_hour.sort_values(
        ["s2_cloud_percent", "gap_h", "pair_date", "sentinel1_id"],
        na_position="last",
    )
    six_hour.to_csv(
        OUT / "same_day_pair_review_le_6h.csv", index=False, encoding="utf-8-sig"
    )

    reused_s2 = pairs["sentinel2_id"].value_counts()
    summary = {
        "input_pair_rows": int(len(pairs)),
        "site_count": int(pairs["site_id"].nunique()),
        "minimum_gap_hours": float(pairs["gap_h"].min()),
        "median_gap_hours": float(pairs["gap_h"].median()),
        "same_date_pairs_within_6h": int(six_hour["same_utc_date"].sum()),
        "pairs_within_6h": int(len(six_hour)),
        "pairs_within_6h_and_s2_tile_cloud_le_40": int(
            (six_hour["s2_cloud_percent"] <= 40).sum()
        ),
        "distinct_s2_items_reused_in_pair_table": int((reused_s2 > 1).sum()),
        "extra_pair_rows_from_reused_s2_items": int((reused_s2 - 1).clip(lower=0).sum()),
        "caveat": (
            "A <=6 h shortlist supports local pixel/visual QA only. It is not a simultaneous matchup; "
            "tile-level cloud cover cannot replace SCL checks; no line was selected or accepted."
        ),
    }
    (OUT / "pair_support_audit_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("Sensor-pair support audit complete; no imagery was downloaded.")
    print(
        f"Candidates: {len(pairs)} within 24 h; {len(six_hour)} within 6 h; "
        f"{summary['pairs_within_6h_and_s2_tile_cloud_le_40']} also have tile cloud <=40%."
    )
    print(
        "Same-day matches remain several hours apart; these are review candidates, "
        "not simultaneous sensor validation."
    )
    print(f"Outputs: {OUT}")


if __name__ == "__main__":
    main()
