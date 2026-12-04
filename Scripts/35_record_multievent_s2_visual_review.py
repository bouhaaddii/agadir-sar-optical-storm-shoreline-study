from __future__ import annotations
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / 'Results/QC/Event_Scenes/MultiEvent_S2_Visual_Review/multievent_s2_visual_review_template.csv'
DECISIONS = ROOT / 'Data/Manifests/multievent_s2_visual_decisions.csv'
ACCEPTED_PAGES = {
    1, 6, 7, 8, 12, 17, 19, 20, 21, 24, 25, 26, 28, 32, 33, 34, 35, 36,
    39, 40, 41, 42, 43, 44, 45, 47, 50, 54, 57, 60, 63, 64, 67, 68,
    71, 72, 75, 76, 77, 79, 80, 81, 83, 84, 85, 87, 88, 89, 91, 92, 93,
    94, 95, 97, 100, 101, 107, 108, 109, 113, 114, 117, 119, 120, 121,
    122, 124, 128, 130, 131, 132, 133, 134, 135, 136, 137, 138, 141, 142,
    143, 144, 145, 147, 149, 151, 154, 155, 157, 159, 160, 161, 164, 165,
    166, 167, 168, 170, 172, 174, 175, 176, 182, 184, 185, 186, 187, 188,
    190, 191, 192, 193, 194, 196, 198, 201, 202, 208, 213, 214, 215, 217,
    218, 219, 222, 223, 225, 226, 227, 233,
}


def main() -> None:
    if not REVIEW.exists():
        raise SystemExit(f'Review template missing: {REVIEW}')
    df = pd.read_csv(REVIEW, dtype=str, keep_default_na=False)
    if len(df) != 234 or df['item_id'].nunique() != len(df):
        raise SystemExit(f'Expected 234 unique reviewed products; found rows={len(df)}, unique={df.item_id.nunique()}')
    required = {'visual_decision_ACCEPT_REJECT','coastal_coverage_issue','land_water_boundary_clear','review_notes','visual_review_date'}
    missing = sorted(required - set(df.columns))
    if missing:
        raise SystemExit('Review columns missing: ' + ', '.join(missing))
    if not ACCEPTED_PAGES.issubset(set(range(1, len(df)+1))):
        raise SystemExit('Accepted page number outside PDF range')

    records = []
    for i, row in df.iterrows():
        page = i + 1
        decision = 'ACCEPT' if page in ACCEPTED_PAGES else 'REJECT'
        if decision == 'ACCEPT':
            issue = 'No major obstruction on the visible coastal edge; per-pixel QA still required.'
            boundary = 'YES'
            notes = ('First-pass RGB/SCL visual screening: coastal land-water edge is sufficiently visible for candidate extraction. '
                     'This does not validate shoreline position; inspect algorithm output and local masks.')
        else:
            issue = 'Cloud, cirrus, shadow, SCL ambiguity, or incomplete edge visibility affects coastal usability.'
            boundary = 'NO'
            notes = ('First-pass RGB/SCL visual screening: exclude from primary candidate extraction because coastal edge visibility '
                     'or clear-pixel support is inadequate/ambiguous. Retain source scene for audit only.')
        prior = str(row['visual_decision_ACCEPT_REJECT']).strip().upper()
        if prior in {'ACCEPT','REJECT'}:
            decision = prior
            notes = str(row['review_notes']).strip() or notes
            issue = str(row['coastal_coverage_issue']).strip() or issue
            boundary = str(row['land_water_boundary_clear']).strip() or boundary
        df.at[i, 'visual_decision_ACCEPT_REJECT'] = decision
        df.at[i, 'coastal_coverage_issue'] = issue
        df.at[i, 'land_water_boundary_clear'] = boundary
        df.at[i, 'review_notes'] = notes + ' Review provenance: assistant first-pass visual triage; analyst should confirm before publication.'
        df.at[i, 'visual_review_date'] = str(row['visual_review_date']).strip() or '2026-12-02'
        records.append({
            'pdf_page': page, 'item_id': row['item_id'], 'acquisition_utc': row['acquisition_utc'],
            'event_ids': row['event_ids'], 'roles': row['roles'], 'decision': decision,
            'coastal_edge_clear': boundary, 'reason': issue,
            'reviewer_provenance': 'Assistant first-pass RGB/SCL visual triage; analyst confirmation required before publication.'
        })

    decisions = pd.DataFrame(records)
    DECISIONS.parent.mkdir(parents=True, exist_ok=True)
    decisions.to_csv(DECISIONS, index=False, encoding='utf-8-sig')
    df.to_csv(REVIEW, index=False, encoding='utf-8-sig')
    print('Recorded first-pass visual decisions for the full multievent Sentinel-2 review set.')
    print(f'Pages/products reviewed: {len(df)}; ACCEPT: {(df.visual_decision_ACCEPT_REJECT == "ACCEPT").sum()}; REJECT: {(df.visual_decision_ACCEPT_REJECT == "REJECT").sum()}')
    print(f'Decision audit: {DECISIONS}')
    print(f'Updated review table: {REVIEW}')
    print('ACCEPT means candidate-extraction eligibility only; it is not shoreline validation.')

if __name__ == '__main__':
    main()
