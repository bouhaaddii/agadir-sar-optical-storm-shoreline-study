from __future__ import annotations
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / 'Data/Manifests/s2_multievent_6h_3d_download_selection.csv'
REVIEW = ROOT / 'Results/QC/Event_Scenes/MultiEvent_S2_Visual_Review/multievent_s2_visual_review_template.csv'
OUT = ROOT / 'Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration'


def main() -> None:
    for path in (SELECTION, REVIEW):
        if not path.exists():
            raise SystemExit(f'Required input missing: {path}')
    selection = pd.read_csv(SELECTION, low_memory=False)
    review = pd.read_csv(REVIEW, low_memory=False)
    if selection['item_id'].isna().any() or review['item_id'].isna().any():
        raise SystemExit('Missing item IDs in selection or review table.')
    if review['item_id'].duplicated().any():
        raise SystemExit('Review table has duplicate products.')
    if len(review) != 234:
        raise SystemExit(f'Expected all 234 visual-review rows, found {len(review)}.')
    decisions = review.set_index('item_id')['visual_decision_ACCEPT_REJECT'].astype(str).str.upper()
    if not decisions.isin(['ACCEPT','REJECT']).all():
        raise SystemExit('Every scene must have ACCEPT or REJECT before integration.')
    selected_ids = set(selection['item_id'].astype(str))
    review_ids = set(review['item_id'].astype(str))
    if selected_ids != review_ids:
        raise SystemExit(f'Selection/review ID mismatch: selection-only={len(selected_ids-review_ids)}, review-only={len(review_ids-selected_ids)}')

    merged = selection.merge(review[[
        'item_id','visual_decision_ACCEPT_REJECT','coastal_coverage_issue',
        'land_water_boundary_clear','review_notes','visual_review_date',
        'scl_clear_classes_2_4_5_6_percent','scl_water_class_6_percent',
        'scl_cloud_cirrus_8_9_10_percent','scl_shadow_class_3_percent',
        'scl_water_land_adjacencies_20m'
    ]], on='item_id', how='left', validate='many_to_one')
    merged['event_role'] = merged['event_id'].astype(str) + ':' + merged['role'].astype(str)
    accepted_roles = merged[merged['visual_decision_ACCEPT_REJECT'].astype(str).str.upper().eq('ACCEPT')].copy()
    accepted_roles = accepted_roles.sort_values(['event_id','role','hours_from_event_boundary','acquisition_utc'])
    accepted_scenes = (accepted_roles.sort_values(['acquisition_utc','item_id'])
                       .drop_duplicates('item_id')
                       .sort_values(['acquisition_utc','item_id']))
    events = merged.sort_values(['event_id','role']).drop_duplicates('event_id')
    event_rows = []
    for event_id, group in merged.groupby('event_id', sort=True):
        out = {'event_id': str(event_id)}
        for c in ('event_start_utc','event_end_utc','event_peak_utc','event_peak_VHM0_m','event_threshold_m','hours_above_threshold','span_hours_first_to_last_exceedance','peak_excess_over_threshold_m','sum_hourly_excess_VHM0_m_hour'):
            if c in group.columns:
                out[c] = group[c].iloc[0]
        nearest = {}
        for role in ('PRE','POST'):
            candidates = accepted_roles[(accepted_roles['event_id'].astype(str)==str(event_id)) & (accepted_roles['role'].astype(str)==role)].copy()
            candidates['hours_from_event_boundary'] = pd.to_numeric(candidates['hours_from_event_boundary'], errors='coerce')
            candidates = candidates.sort_values(['hours_from_event_boundary','acquisition_utc'])
            out[f'{role.lower()}_accepted_scene_count'] = int(candidates['item_id'].nunique())
            if not candidates.empty:
                c = candidates.iloc[0]
                nearest[role] = c
                out[f'{role.lower()}_nearest_item_id'] = str(c['item_id'])
                out[f'{role.lower()}_nearest_acquisition_utc'] = str(c['acquisition_utc'])
                out[f'{role.lower()}_nearest_boundary_gap_hours'] = float(c['hours_from_event_boundary'])
            else:
                out[f'{role.lower()}_nearest_item_id'] = ''
                out[f'{role.lower()}_nearest_acquisition_utc'] = ''
                out[f'{role.lower()}_nearest_boundary_gap_hours'] = None
        complete = len(nearest) == 2
        out['accepted_s2_pre_post_pair'] = bool(complete)
        if complete:
            out['nearest_pair_interval_days'] = float((pd.to_datetime(nearest['POST']['acquisition_utc'], utc=True)-pd.to_datetime(nearest['PRE']['acquisition_utc'], utc=True)).total_seconds()/86400)
        else:
            out['nearest_pair_interval_days'] = None
        out['interpretation_status'] = 'visual_scene_support_only_not_shoreline_validation'
        event_rows.append(out)

    OUT.mkdir(parents=True, exist_ok=True)
    scenes_path = OUT / 'accepted_multievent_s2_scene_inventory.csv'
    roles_path = OUT / 'accepted_multievent_s2_event_role_assignments.csv'
    support_path = OUT / 'multievent_s2_event_pair_support.csv'
    decisions_path = OUT / 'multievent_s2_review_decision_summary.csv'
    accepted_scenes.to_csv(scenes_path, index=False, encoding='utf-8-sig')
    accepted_roles.to_csv(roles_path, index=False, encoding='utf-8-sig')
    pd.DataFrame(event_rows).to_csv(support_path, index=False, encoding='utf-8-sig')
    review.groupby('visual_decision_ACCEPT_REJECT', as_index=False).agg(
        products=('item_id','nunique'), median_clear_scl_percent=('scl_clear_classes_2_4_5_6_percent','median'),
        median_cloud_cirrus_percent=('scl_cloud_cirrus_8_9_10_percent','median')
    ).to_csv(decisions_path, index=False, encoding='utf-8-sig')
    support = pd.DataFrame(event_rows)
    result = {
        'selected_products': int(len(review)),
        'accepted_unique_products': int(accepted_scenes['item_id'].nunique()),
        'rejected_unique_products': int((decisions == 'REJECT').sum()),
        'accepted_event_role_rows': int(len(accepted_roles)),
        'events_in_cohort': int(len(support)),
        'events_with_accepted_pre_and_post_scene': int(support['accepted_s2_pre_post_pair'].sum()),
        'events_without_complete_accepted_pair': support.loc[~support['accepted_s2_pre_post_pair'],'event_id'].astype(str).tolist(),
        'method': 'Assistant first-pass visual triage of natural-colour RGB and SCL panels; all ACCEPT rows require analyst confirmation before publication.',
        'limitation': 'ACCEPT indicates candidate-extraction eligibility only. It is not shoreline validation, a measured event response, or proof of cloud-free shoreline pixels.'
    }
    (OUT/'multievent_s2_review_integration_summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Multi-event S2 visual decisions integrated; source rasters and catalogue selection were read only.')
    print(f"Accepted/rejected unique products: {result['accepted_unique_products']}/{result['rejected_unique_products']}")
    print(f"Events with accepted pre and post scenes: {result['events_with_accepted_pre_and_post_scene']}/{result['events_in_cohort']}")
    print(f'Accepted scene inventory: {scenes_path}')
    print(f'Accepted event-role assignments: {roles_path}')
    print(f'Event pair support: {support_path}')
    print('Scene acceptance is candidate support only; do not describe it as shoreline validation.')

if __name__ == '__main__':
    main()
