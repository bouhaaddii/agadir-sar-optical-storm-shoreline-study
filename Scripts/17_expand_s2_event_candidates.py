from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "Data/Manifests/sar_optical_scene_catalog.csv"
EVENTS = ROOT / "Results/Tables/Storm_Events/storm_event_pilot_one_per_year.csv"
PILOT = ROOT / "Results/Tables/Storm_Events/storm_event_pilot_scene_selection.csv"
OUT = ROOT / "Results/Tables/Storm_Events"
WINDOW_DAYS = 14
TILE_CLOUD_SCREEN = 40.0


def main() -> None:
    for path in (CATALOG, EVENTS, PILOT):
        if not path.exists():
            raise SystemExit(f"Required input is missing: {path}")
    catalog = pd.read_csv(CATALOG, low_memory=False)
    catalog["time"] = pd.to_datetime(catalog["acquisition_utc"], utc=True, errors="coerce")
    scenes = catalog[(catalog["sensor"].astype(str).str.upper() == "S2") & catalog["time"].notna()].copy()
    events = pd.read_csv(EVENTS, low_memory=False)
    pilot = pd.read_csv(PILOT, low_memory=False)
    pilot = pilot[pilot["selected_for_download"].astype(str).str.upper() == "YES"].copy()
    pilot_s2 = pilot[pilot["sensor"].astype(str).str.upper() == "S2"].drop_duplicates("item_id")
    pilot_s2["item_id"] = pilot_s2["item_id"].astype(str)

    candidates: list[dict] = []
    item_context: dict[str, dict] = {}
    for event in events.itertuples(index=False):
        start = pd.to_datetime(event.event_start_utc, utc=True)
        end = pd.to_datetime(event.event_end_utc, utc=True)
        slots = (
            ("S2_PRE", start - pd.Timedelta(days=WINDOW_DAYS), start, start),
            ("S2_POST", end, end + pd.Timedelta(days=WINDOW_DAYS), end),
        )
        for role, lower, upper, boundary in slots:
            subset = scenes[(scenes["time"] >= lower) & (scenes["time"] <= upper)].copy()
            subset["hours_from_boundary"] = (subset["time"] - boundary).dt.total_seconds() / 3600
            for _, scene in subset.iterrows():
                cloud = pd.to_numeric(pd.Series([scene.get("cloud_percent")]), errors="coerce").iloc[0]
                gap_days = abs(float(scene["hours_from_boundary"])) / 24.0
                score = gap_days + (0.10 * float(cloud) if pd.notna(cloud) else 4.0)
                candidates.append({
                    "event_id": event.event_id,
                    "event_start_utc": start.isoformat(),
                    "event_end_utc": end.isoformat(),
                    "event_peak_utc": event.event_peak_utc,
                    "role": role,
                    "item_id": scene["item_id"],
                    "acquisition_utc": scene["acquisition_utc"],
                    "hours_from_event_boundary": float(scene["hours_from_boundary"]),
                    "absolute_gap_days": gap_days,
                    "cloud_percent_tile": float(cloud) if pd.notna(cloud) else np.nan,
                    "proximity_cloud_priority_score": score,
                    "platform": scene.get("platform", ""),
                    "assets_json": scene["assets_json"],
                    "already_in_original_pilot": scene["item_id"] in set(pilot_s2["item_id"]),
                    "tile_cloud_pass_le_40": bool(pd.notna(cloud) and float(cloud) <= TILE_CLOUD_SCREEN),
                })
                context = item_context.setdefault(scene["item_id"], {"event_ids": set(), "roles": set(), "source": scene.to_dict()})
                context["event_ids"].add(str(event.event_id))
                context["roles"].add(f"{event.event_id}:{role}")

    candidate_table = pd.DataFrame(candidates).sort_values(
        ["event_id", "role", "proximity_cloud_priority_score", "acquisition_utc"],
        ascending=[True, True, True, True],
    )
    candidate_path = OUT / "storm_event_s2_alternate_scene_candidates_14d.csv"
    candidate_table.to_csv(candidate_path, index=False, encoding="utf-8-sig")

    pilot_ids = set(pilot_s2["item_id"])
    selected_ids = pilot_ids | set(candidate_table.loc[candidate_table["tile_cloud_pass_le_40"], "item_id"].astype(str))
    rows: list[dict] = []
    pilot_by_id = pilot_s2.drop_duplicates("item_id").set_index("item_id")
    for item_id in sorted(selected_ids):
        if item_id in pilot_by_id.index:
            src = pilot_by_id.loc[item_id].to_dict()
            # set_index removes the key from each row dictionary; restore it explicitly.
            src["item_id"] = item_id
        else:
            src = item_context[item_id]["source"]
            src = {
                "site_id": src.get("site_id", "Anza_Agadir"),
                "sensor": "S2",
                "collection": src.get("collection", ""),
                "event_id": "",
                "event_start_utc": "",
                "event_end_utc": "",
                "event_peak_utc": "",
                "event_peak_VHM0_m": np.nan,
                "window_days": WINDOW_DAYS,
                "role": "S2_ALTERNATE",
                "item_id": item_id,
                "acquisition_utc": src.get("acquisition_utc", ""),
                "hours_from_event_boundary": np.nan,
                "cloud_percent": src.get("cloud_percent", np.nan),
                "platform": src.get("platform", ""),
                "orbit_state": src.get("orbit_state", ""),
                "relative_orbit": src.get("relative_orbit", ""),
                "sar_mode": "",
                "polarizations": "",
                "assets_json": src.get("assets_json", "{}"),
                "local_scene_QA": "NOT_AVAILABLE",
                "review_notes": "Alternate S2 candidate: catalogue cloud screen only; local SCL review required.",
            }
        ctx = item_context.get(item_id, {"event_ids": set(), "roles": set()})
        original_events = {x.strip() for x in str(src.get("event_ids", "")).split(";") if x.strip()}
        original_roles = {x.strip() for x in str(src.get("roles", "")).split(";") if x.strip()}
        event_ids = original_events | ctx["event_ids"]
        roles = original_roles | ctx["roles"]
        src["sensor"] = "S2"
        src["selected_for_download"] = "YES"
        src["event_ids"] = ";".join(sorted(event_ids))
        src["roles"] = ";".join(sorted(roles))
        src["alternate_candidate_in_14d"] = item_id not in pilot_ids
        rows.append(src)

    # Keep the original 24 S1 pilot rows so the expanded selection is a complete rerunnable manifest.
    for _, src in pilot[pilot["sensor"].astype(str).str.upper() == "S1"].drop_duplicates("item_id").iterrows():
        item = src.to_dict()
        item["alternate_candidate_in_14d"] = False
        rows.append(item)

    selection = pd.DataFrame(rows).drop_duplicates("item_id")
    if selection["item_id"].isna().any() or selection["item_id"].astype(str).str.strip().eq("").any():
        raise RuntimeError("Expanded download selection contains a missing item_id; refusing to write it.")
    retained_pilot_ids = set(selection.loc[selection["sensor"].astype(str).str.upper() == "S2", "item_id"].astype(str))
    missing_pilot_ids = pilot_ids - retained_pilot_ids
    if missing_pilot_ids:
        raise RuntimeError(f"Expanded selection dropped original S2 pilot items: {sorted(missing_pilot_ids)}")
    selection_path = OUT / "storm_event_s2_expanded_download_selection.csv"
    selection.to_csv(selection_path, index=False, encoding="utf-8-sig")
    summary = {
        "pilot_events": int(events["event_id"].nunique()),
        "candidate_rows_within_each_14d_window": int(len(candidate_table)),
        "unique_s2_products_within_windows": int(candidate_table["item_id"].nunique()),
        "unique_candidates_with_tile_cloud_le_40": int(candidate_table.loc[candidate_table["tile_cloud_pass_le_40"], "item_id"].nunique()),
        "original_s2_pilot_products_retained": int(len(pilot_ids)),
        "expanded_selection_unique_products_all_sensors": int(selection["item_id"].nunique()),
        "expanded_selection_s2_products": int((selection["sensor"].astype(str).str.upper() == "S2").sum()),
        "expanded_selection_s1_products": int((selection["sensor"].astype(str).str.upper() == "S1").sum()),
        "tile_cloud_screen_percent": TILE_CLOUD_SCREEN,
        "window_days_each_side": WINDOW_DAYS,
        "interpretation": "Tile cloud is used only to prioritize additional candidates. All included scenes still require local SCL, coastal coverage, and visual review. No shoreline or storm impact is inferred.",
    }
    (OUT / "storm_event_s2_expanded_selection_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Expanded Sentinel-2 storm-window candidate inventory complete; imagery was not downloaded or changed.")
    print(f"S2 candidate rows: {len(candidate_table)}; unique products: {summary['unique_s2_products_within_windows']}")
    print(f"Tile-cloud screen <=40%: {summary['unique_candidates_with_tile_cloud_le_40']} unique products")
    print(f"Download selection: {summary['expanded_selection_unique_products_all_sensors']} products total "
          f"({summary['expanded_selection_s1_products']} S1 + {summary['expanded_selection_s2_products']} S2)")
    print(f"Candidate table: {candidate_path}")
    print(f"Selection: {selection_path}")
    print("Tile cloud is a screening value only; inspect SCL and coastal pixels before accepting scenes.")


if __name__ == "__main__":
    main()
