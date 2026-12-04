"""Build an expanded Sentinel-2 event cohort from catalogue support.

Eligibility is a reproducible screening rule, not scene QA or proof of impact:
P95 wave event, at least 6 exceedance hours, and S2 acquisition on both sides
within 3 days of event start/end. Downloads remain AOI-clipped COG selections.
"""
from pathlib import Path
import json
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "Results/Tables/Storm_Events/storm_event_candidates_primary_P95.csv"
SUPPORT = ROOT / "Results/Tables/Storm_Events/storm_event_sensor_support_by_window.csv"
SCENES = ROOT / "Results/Tables/Storm_Events/storm_event_nearest_scenes_7d.csv"
OUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Cohort"
SELECTION = ROOT / "Data/Manifests/s2_multievent_6h_3d_download_selection.csv"


def main() -> None:
    for path in (EVENTS, SUPPORT, SCENES):
        if not path.exists():
            raise SystemExit(f"Required input missing: {path}")
    OUT.mkdir(parents=True, exist_ok=True)
    events = pd.read_csv(EVENTS, low_memory=False)
    support = pd.read_csv(SUPPORT, low_memory=False)
    scenes = pd.read_csv(SCENES, low_memory=False)

    events["hours_above_threshold"] = pd.to_numeric(events["hours_above_threshold"], errors="coerce")
    eligible = events.loc[events["hours_above_threshold"].ge(6)].copy()
    sup3 = support.loc[pd.to_numeric(support["window_days_each_side"], errors="coerce").eq(3)].copy()
    sup3 = sup3.loc[sup3["S2_pre_post_supported"].astype(str).str.lower().eq("true")]
    cohort = eligible.merge(sup3[["event_id", "S2_pre_post_supported"]], on="event_id", how="inner", validate="one_to_one")

    s2 = scenes.loc[scenes["sensor"].astype(str).str.upper().eq("S2")].copy()
    s2 = s2.loc[s2["event_id"].isin(cohort["event_id"])].copy()
    s2["hours_from_event_boundary"] = pd.to_numeric(s2["hours_from_event_boundary"], errors="coerce")
    s2 = s2.loc[s2["role"].isin(["PRE", "POST"])].copy()
    # This table stores nearest products for ±7 d. The selected products are
    # nearest on their respective side, so all eligible ≤3 d events must have
    # corresponding role gaps ≤72 h. Keep the explicit guard regardless.
    role_counts = s2.groupby(["event_id", "role"]).size().unstack(fill_value=0)
    for role in ("PRE", "POST"):
        if role not in role_counts:
            role_counts[role] = 0
    valid_ids = role_counts.index[(role_counts["PRE"] >= 1) & (role_counts["POST"] >= 1)]
    s2 = s2.loc[s2["event_id"].isin(valid_ids)].copy()
    event_gap_ok = s2.groupby("event_id")["hours_from_event_boundary"].apply(lambda x: x.notna().all() and x.le(72).all())
    valid_ids = event_gap_ok.index[event_gap_ok]
    cohort = cohort.loc[cohort["event_id"].isin(valid_ids)].copy()
    s2 = s2.loc[s2["event_id"].isin(valid_ids)].copy()
    if s2.empty:
        raise SystemExit("No event met the duration and Sentinel-2 support rules.")

    selected_cols = [
        "event_id", "event_start_utc", "event_end_utc", "event_peak_utc",
        "event_peak_VHM0_m", "event_threshold_m", "window_days", "sensor", "role",
        "item_id", "acquisition_utc", "hours_from_event_boundary", "cloud_percent",
        "platform", "orbit_state", "relative_orbit", "sar_mode", "polarizations",
        "assets_json",
    ]
    cohort = cohort.rename(columns={
        "start_utc": "event_start_utc", "end_utc": "event_end_utc", "peak_utc": "event_peak_utc",
        "peak_VHM0_m": "event_peak_VHM0_m", "threshold_at_peak_m": "event_threshold_m",
    })
    scene_cols = [c for c in selected_cols if c in s2.columns]
    out = s2[scene_cols].merge(
        cohort[["event_id", "hours_above_threshold", "span_hours_first_to_last_exceedance",
                "peak_excess_over_threshold_m", "sum_hourly_excess_VHM0_m_hour"]],
        on="event_id", how="left", validate="many_to_one",
    )
    out["selection_basis"] = "P95 event >=6 exceedance hours; nearest Sentinel-2 PRE and POST scenes each <=72 h from event boundary"
    out["selected_for_download"] = "YES"
    out["local_scene_QA"] = "NOT_REVIEWED"
    out["review_notes"] = "Catalogue-supported acquisition only; SCL and visual coastline QA required after download. No event impact assumed."
    SELECTION.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(SELECTION, index=False, encoding="utf-8-sig")

    event_summary = cohort[[
        "event_id", "event_start_utc", "event_end_utc", "event_peak_utc", "hours_above_threshold",
        "span_hours_first_to_last_exceedance", "event_peak_VHM0_m", "event_threshold_m",
        "peak_excess_over_threshold_m", "sum_hourly_excess_VHM0_m_hour",
    ]].copy()
    gaps = s2.groupby(["event_id", "role"], as_index=False).agg(
        item_id=("item_id", "first"), acquisition_utc=("acquisition_utc", "first"),
        boundary_gap_hours=("hours_from_event_boundary", "first"), tile_cloud_percent=("cloud_percent", "first"),
    )
    gaps = gaps.pivot(index="event_id", columns="role", values="boundary_gap_hours").reset_index()
    event_summary = event_summary.merge(gaps, on="event_id", how="left", validate="one_to_one")
    event_summary["catalogue_support_only_not_QA"] = True
    event_summary.to_csv(OUT / "multievent_s2_cohort_event_support.csv", index=False, encoding="utf-8-sig")

    unique_items = out.drop_duplicates("item_id")
    summary = {
        "p95_events_total": int(len(events)),
        "p95_events_duration_at_least_6h": int(events["hours_above_threshold"].ge(6).sum()),
        "events_with_s2_pre_post_within_3d_and_duration_at_least_6h": int(cohort["event_id"].nunique()),
        "event_role_rows": int(len(out)),
        "unique_s2_products_to_download_or_reuse": int(unique_items["item_id"].nunique()),
        "unique_products_shared_by_multiple_event_roles": int((out.groupby("item_id").size() > 1).sum()),
        "maximum_pre_or_post_boundary_gap_hours": float(pd.to_numeric(out["hours_from_event_boundary"], errors="coerce").max()),
        "selection_table": str(SELECTION),
        "event_support_table": str(OUT / "multievent_s2_cohort_event_support.csv"),
        "eligibility": "P95 event, >=6 hours above threshold, nearest S2 scene before start and after end with each boundary gap <=72 hours",
        "caveats": [
            "Catalogue support does not establish clear coastal pixels, valid waterline extraction, or event impact.",
            "selected_for_download=YES authorizes technical transfer only; all downloaded scenes require local SCL and visual review.",
            "Adjacent events can share products; product reuse is recorded and must be handled in inference.",
            "This cohort is an eligibility screen, not a final independent sample or causal design.",
        ],
    }
    (OUT / "multievent_s2_cohort_metadata.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Expanded Sentinel-2 event-cohort selection prepared; catalogue and prior analyses were read only.")
    print(f"Eligible events: {summary['events_with_s2_pre_post_within_3d_and_duration_at_least_6h']}; unique S2 products: {summary['unique_s2_products_to_download_or_reuse']}")
    print(f"Event-role rows: {summary['event_role_rows']}; reused product-role selections: {summary['unique_products_shared_by_multiple_event_roles']}")
    print(f"Download selection: {SELECTION}")
    print(f"Event support and metadata: {OUT}")
    print("Download selection marks only technical transfer; scene QA and candidate-line acceptance remain separate.")


if __name__ == "__main__":
    main()
