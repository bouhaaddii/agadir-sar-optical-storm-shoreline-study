from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "Results/Tables/Storm_Events"
PILOT_REVIEW = ROOT / "Results/QC/Event_Scenes/Visual_Review/event_scene_visual_review_template.csv"
ALT_REVIEW = ROOT / "Results/QC/Event_Scenes/Expanded_S2_Visual_Review/alternate_s2_visual_review_template.csv"
EXPANDED = TABLES / "storm_event_s2_expanded_download_selection.csv"
EVENTS = TABLES / "storm_event_pilot_one_per_year.csv"
OUT = TABLES / "Expanded_S2_Review_Integration"


def parse_roles(value: object) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    for token in str(value or "").split(";"):
        token = token.strip()
        if not token or ":" not in token:
            continue
        event_id, role = token.split(":", 1)
        if role in {"S2_PRE", "S2_POST"}:
            parsed.append((event_id, role))
    return parsed


def main() -> None:
    required = (PILOT_REVIEW, ALT_REVIEW, EXPANDED, EVENTS)
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise SystemExit("Required review/inventory input missing: " + "; ".join(missing))

    pilot = pd.read_csv(PILOT_REVIEW, low_memory=False)
    alternate = pd.read_csv(ALT_REVIEW, low_memory=False)
    expanded = pd.read_csv(EXPANDED, low_memory=False)
    events = pd.read_csv(EVENTS, low_memory=False)
    if "visual_decision_ACCEPT_REJECT" not in pilot or "visual_decision_ACCEPT_REJECT" not in alternate:
        raise SystemExit("A visual decision column is missing from a review table.")

    alternate = alternate[alternate["visual_decision_ACCEPT_REJECT"].astype(str).str.upper().isin(["ACCEPT", "REJECT"])].copy()
    if len(alternate) != alternate["item_id"].nunique() or alternate["item_id"].isna().any():
        raise SystemExit("Alternate review rows contain missing or duplicate item IDs.")
    selected_alternates = set(
        expanded.loc[
            expanded["alternate_candidate_in_14d"].astype(str).str.lower().eq("true"), "item_id"
        ].astype(str)
    )
    reviewed_alternates = set(alternate["item_id"].astype(str))
    if selected_alternates != reviewed_alternates:
        raise SystemExit(
            f"Alternate review/selection mismatch: {len(selected_alternates - reviewed_alternates)} unreviewed, "
            f"{len(reviewed_alternates - selected_alternates)} not selected."
        )

    event_bounds = events.copy()
    event_bounds["event_start_utc"] = pd.to_datetime(event_bounds["event_start_utc"], utc=True, errors="coerce")
    event_bounds["event_end_utc"] = pd.to_datetime(event_bounds["event_end_utc"], utc=True, errors="coerce")
    bounds = event_bounds.set_index("event_id")[["event_start_utc", "event_end_utc"]].to_dict("index")

    scene_rows: list[dict] = []
    role_rows: list[dict] = []

    # Original pilot rows carry one event-role assignment per reviewed scene.
    accepted_pilot = pilot[
        (pilot["sensor"].astype(str).str.upper() == "S2")
        & (pilot["visual_decision_ACCEPT_REJECT"].astype(str).str.upper() == "ACCEPT")
    ]
    for row in accepted_pilot.to_dict("records"):
        item_id = str(row["item_id"])
        acq = pd.to_datetime(row["acquisition_utc"], utc=True, errors="coerce")
        record = {
            "item_id": item_id,
            "acquisition_utc": row["acquisition_utc"],
            "source_group": "original_pilot",
            "visual_decision": "ACCEPT",
            "cloud_percent_tile": row.get("cloud_percent", None),
            "scl_clear_fraction_percent": None,
            "scl_cloud_cirrus_fraction_percent": None,
            "scl_shadow_fraction_percent": None,
            "review_notes": row.get("review_notes", ""),
        }
        scene_rows.append(record)
        role = str(row["role"])
        event_id = str(row["event_id"])
        if event_id in bounds and role in {"S2_PRE", "S2_POST"} and pd.notna(acq):
            boundary = bounds[event_id]["event_start_utc"] if role == "S2_PRE" else bounds[event_id]["event_end_utc"]
            gap_hours = abs((boundary - acq).total_seconds()) / 3600 if pd.notna(boundary) else None
            role_rows.append({**record, "event_id": event_id, "role": role, "gap_hours_from_event_boundary": gap_hours})

    # Alternate products may be relevant to one or more pilot event windows.
    for row in alternate[alternate["visual_decision_ACCEPT_REJECT"].astype(str).str.upper() == "ACCEPT"].to_dict("records"):
        record = {
            "item_id": str(row["item_id"]),
            "acquisition_utc": row["acquisition_utc"],
            "source_group": "14_day_alternate",
            "visual_decision": "ACCEPT",
            "cloud_percent_tile": row.get("cloud_percent_tile", None),
            "scl_clear_fraction_percent": row.get("scl_clear_fraction_percent", None),
            "scl_cloud_cirrus_fraction_percent": row.get("scl_cloud_cirrus_fraction_percent", None),
            "scl_shadow_fraction_percent": row.get("scl_shadow_fraction_percent", None),
            "review_notes": row.get("review_notes", ""),
        }
        scene_rows.append(record)
        acq = pd.to_datetime(row["acquisition_utc"], utc=True, errors="coerce")
        for event_id, role in parse_roles(row.get("roles", "")):
            if event_id not in bounds or pd.isna(acq):
                continue
            boundary = bounds[event_id]["event_start_utc"] if role == "S2_PRE" else bounds[event_id]["event_end_utc"]
            gap_hours = abs((boundary - acq).total_seconds()) / 3600 if pd.notna(boundary) else None
            role_rows.append({**record, "event_id": event_id, "role": role, "gap_hours_from_event_boundary": gap_hours})

    scene_table = pd.DataFrame(scene_rows).drop_duplicates("item_id").sort_values("acquisition_utc")
    roles = pd.DataFrame(role_rows).drop_duplicates(["event_id", "role", "item_id"])
    if roles.empty:
        raise SystemExit("No accepted S2 scene-role assignments were produced.")

    summaries: list[dict] = []
    for event_id in events["event_id"].astype(str):
        result: dict = {"event_id": event_id}
        role_groups: dict[str, pd.DataFrame] = {}
        for role in ("S2_PRE", "S2_POST"):
            group = roles[(roles["event_id"] == event_id) & (roles["role"] == role)].copy()
            group["gap_hours_from_event_boundary"] = pd.to_numeric(group["gap_hours_from_event_boundary"], errors="coerce")
            group = group.sort_values(["gap_hours_from_event_boundary", "acquisition_utc"])
            role_groups[role] = group
            result[f"{role.lower()}_accepted_scenes"] = int(group["item_id"].nunique())
            result[f"{role.lower()}_nearest_date"] = str(group.iloc[0]["acquisition_utc"])[:10] if not group.empty else ""
            result[f"{role.lower()}_nearest_gap_hours"] = float(group.iloc[0]["gap_hours_from_event_boundary"]) if not group.empty and pd.notna(group.iloc[0]["gap_hours_from_event_boundary"]) else None
            result[f"{role.lower()}_nearest_item_id"] = str(group.iloc[0]["item_id"]) if not group.empty else ""
        pre = role_groups["S2_PRE"]
        post = role_groups["S2_POST"]
        result["accepted_s2_pre_post_pair"] = bool(not pre.empty and not post.empty)
        if not pre.empty and not post.empty:
            pre_time = pd.to_datetime(pre.iloc[0]["acquisition_utc"], utc=True)
            post_time = pd.to_datetime(post.iloc[0]["acquisition_utc"], utc=True)
            result["nearest_pair_interval_days"] = float((post_time - pre_time).total_seconds() / 86400)
        else:
            result["nearest_pair_interval_days"] = None
        summaries.append(result)

    support = pd.DataFrame(summaries)
    OUT.mkdir(parents=True, exist_ok=True)
    scene_path = OUT / "accepted_s2_scene_inventory.csv"
    roles_path = OUT / "accepted_s2_event_role_assignments.csv"
    support_path = OUT / "s2_pre_post_event_support.csv"
    scene_table.to_csv(scene_path, index=False, encoding="utf-8-sig")
    roles.to_csv(roles_path, index=False, encoding="utf-8-sig")
    support.to_csv(support_path, index=False, encoding="utf-8-sig")

    summary = {
        "original_pilot_s2_accepted_scenes": int(accepted_pilot["item_id"].nunique()),
        "alternate_s2_scenes_reviewed": int(len(alternate)),
        "alternate_s2_scenes_accepted": int((alternate["visual_decision_ACCEPT_REJECT"].astype(str).str.upper() == "ACCEPT").sum()),
        "accepted_unique_s2_scenes": int(scene_table["item_id"].nunique()),
        "accepted_event_role_assignments": int(len(roles)),
        "pilot_events": int(len(support)),
        "events_with_accepted_s2_pre_and_post": int(support["accepted_s2_pre_post_pair"].sum()),
        "events_without_complete_s2_pair": support.loc[~support["accepted_s2_pre_post_pair"], "event_id"].tolist(),
        "outputs": {"scene_inventory": str(scene_path), "event_role_assignments": str(roles_path), "support": str(support_path)},
        "caveat": "This is visual usability support for candidate extraction, not shoreline validation or evidence of a storm response. All accepted scenes still require pixel-level SCL masking and downstream spatial-continuity checks.",
    }
    (OUT / "s2_review_integration_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Reviewed Sentinel-2 scene integration complete; source rasters were read only.")
    print(f"Accepted unique S2 scenes: {summary['accepted_unique_s2_scenes']}; event-role assignments: {len(roles)}")
    print(f"Events with at least one accepted S2 pre- and post-scene: {summary['events_with_accepted_s2_pre_and_post']}/{len(support)}")
    print(f"Support table: {support_path}")
    print(f"Scene inventory: {scene_path}")
    print("This identifies observation support only; it does not extract or validate waterlines.")


if __name__ == "__main__":
    main()
