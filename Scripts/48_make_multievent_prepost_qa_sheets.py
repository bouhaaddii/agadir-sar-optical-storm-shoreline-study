from pathlib import Path
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
context_path = ROOT / 'Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/multievent_s2_displacement_wave_ssh_context.csv'
qa_dir = ROOT / 'Results/QC/Event_Scenes/MultiEvent_S2_Candidate_Waterlines'
out_dir = ROOT / 'Results/QC/MultiEvent_PrePost_Visual_Review'
out_dir.mkdir(parents=True, exist_ok=True)
pairs = pd.read_csv(context_path).sort_values(['event_peak_utc', 'event_id']).reset_index(drop=True)
font = ImageFont.truetype('arial.ttf', 21)
font_small = ImageFont.truetype('arial.ttf', 16)
thumb_w, thumb_h = 800, 465
sheet_w = 1640
rows_per_sheet = 3
sheet_h = 95 + rows_per_sheet * 525
review_rows = []
visual_flags = {
    ('E0552', 'post'): 'Bright surf/foam band at the shoreline; transition may represent swash rather than a stable waterline.',
    ('E0578', 'pre'): 'NDWI-Otsu boundary departs markedly from the other candidate boundaries near the southern beach; method sensitivity is important.',
    ('E0605', 'post'): 'Strong water-surface texture and irregular nearshore SCL classes; inspect boundary-method agreement closely.',
    ('E0614', 'post'): 'SCL panel contains extensive flagged pixels; common pre/post support is only 490 m (44 paired rows).',
    ('E0618', 'post'): 'Bright surf/foam along parts of the shore may displace the optical transition.',
    ('E0630', 'pre'): 'Cloud patches reach the land/coastal strip; inspect the affected northern segment and valid support.',
    ('E0634', 'post'): 'Cloud near the upper coastal strip; inspect the masked section for continuity.',
    ('E0635', 'post'): 'Cloud over the upper shoreline; inspect method agreement and the retained segment.',
    ('E0639', 'post'): 'Cloud obscures much of the coastal strip; only 10 candidate rows and 90 m common support remain. High-priority support limitation.',
    ('E0650', 'pre'): 'Cloud over the sea and parts of the land; visible shoreline remains, but inspect the cloud-adjacent segment.',
    ('E0654', 'post'): 'Strong wave/glint texture and unusually noisy SCL appearance over water; inspect candidate-method agreement.',
    ('E0662', 'pre'): 'Bright surf/foam band along the shore; optical boundary may be swash-sensitive.',
}
for page, start in enumerate(range(0, len(pairs), rows_per_sheet), 1):
    chunk = pairs.iloc[start:start + rows_per_sheet]
    canvas = Image.new('RGB', (sheet_w, sheet_h), 'white')
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 14), f'Pre/post optical candidate QA — sheet {page:02d}', fill='black', font=font)
    for j, (_, row) in enumerate(chunk.iterrows()):
        y = 48 + j * 525
        peak = pd.to_datetime(row['event_peak_utc'], utc=True).strftime('%Y-%m-%d %H:%M UTC')
        title = f"{row['event_id']} | peak {peak} | Hs={row['peak_VHM0_m']:.2f} m | interval={row['pre_post_scene_interval_days']:.1f} d"
        draw.text((24, y), title, fill='black', font=font_small)
        for col, role in enumerate(('pre', 'post')):
            scene = str(row[f'{role}_supported_scene'])
            date = str(row[f'{role}_date'])
            img_path = qa_dir / f'{scene}_candidate_QA.png'
            im = Image.open(img_path).convert('RGB')
            im.thumbnail((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            x = 18 + col * 810
            draw.text((x + 4, y + 23), f'{role.upper()} scene — {date}', fill='black', font=font_small)
            canvas.paste(im, (x, y + 48))
            review_rows.append({
                'event_id': row['event_id'], 'role': role, 'scene_id': scene,
                'acquisition_date': date, 'candidate_qa_image': str(img_path),
                'assistant_screening': 'FLAG_FOR_CLOSE_REVIEW' if (row['event_id'], role) in visual_flags else 'NO_GROSS_ARTIFACT_AT_SHEET_SCALE',
                'notes': visual_flags.get((row['event_id'], role), 'No obvious gross artifact at contact-sheet scale; not a positional validation.')
            })
    draw.text((24, sheet_h - 25), 'Candidate waterlines only; this sheet does not establish shoreline accuracy or event causation.', fill='#444444', font=font_small)
    canvas.save(out_dir / f'Figure_pre_post_candidate_QA_sheet_{page:02d}.png', optimize=True)
pd.DataFrame(review_rows).to_csv(out_dir / 'pre_post_scene_visual_review.csv', index=False)
(out_dir / 'review_scope.txt').write_text(
    'Visual comparison sheets for the 33 paired events (66 pre/post scene panels).\n'
    'The existing candidate selection and analysis outputs are unchanged.\n'
    'A first-pass visual screening was made from the contact sheets. FLAG_FOR_CLOSE_REVIEW entries are prioritised below.\n'
    'NO_GROSS_ARTIFACT_AT_SHEET_SCALE is not an acceptance decision or positional validation. Existing candidate selections and analyses were not changed.\n',
    encoding='utf-8'
)
print(f'Events: {len(pairs)}; scene panels: {len(review_rows)}; sheets: {(len(pairs)+rows_per_sheet-1)//rows_per_sheet}; output: {out_dir}')
