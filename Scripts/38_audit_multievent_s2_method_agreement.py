from __future__ import annotations
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely.geometry import LineString, mapping

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "Results/QC/Event_Scenes/MultiEvent_S2_Candidate_Waterlines"
POINTS = BASE / "s2_candidate_transition_points_WGS84.geojson"
SCENES = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/accepted_multievent_s2_scene_inventory.csv"
ROLES = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/accepted_multievent_s2_event_role_assignments.csv"
OUT = BASE / "Method_Agreement"
CRS_PROJECTED = "EPSG:32629"
CRS_WGS84 = "EPSG:4326"
TOLERANCES_M = (10, 20, 30, 50, 100)
CONSENSUS_TOLERANCE_M = 30
MIN_SEGMENT_ROWS = 8
MAX_ROW_GAP = 2

def main():
    for path in (POINTS, SCENES, ROLES):
        if not path.exists():
            raise SystemExit(f"Required input missing: {path}")
    OUT.mkdir(parents=True, exist_ok=True)
    gj = json.loads(POINTS.read_text(encoding="utf-8"))
    scenes = pd.read_csv(SCENES, low_memory=False).drop_duplicates("item_id")
    roles_df = pd.read_csv(ROLES, low_memory=False)
    to_xy = Transformer.from_crs(CRS_WGS84, CRS_PROJECTED, always_xy=True)
    to_ll = Transformer.from_crs(CRS_PROJECTED, CRS_WGS84, always_xy=True)

    grouped = defaultdict(lambda: defaultdict(dict))
    for feat in gj.get("features", []):
        prop = feat.get("properties", {})
        item, method, row = prop.get("item_id"), prop.get("method"), prop.get("row")
        coords = feat.get("geometry", {}).get("coordinates")
        if not item or not method or row is None or not coords:
            continue
        x, y = to_xy.transform(float(coords[0]), float(coords[1]))
        grouped[str(item)][str(method)].setdefault(int(row), (float(x), float(y)))

    role_map = defaultdict(list)
    for record in roles_df.to_dict("records"):
        role_map[str(record["item_id"])].append({
            "event_id": str(record.get("event_id", "")),
            "role": str(record.get("role", "")),
            "gap_hours_from_event_boundary": record.get("gap_hours_from_event_boundary")
        })

    scene_rows = []
    consensus_features = []
    position_records = []
    for scene in scenes.sort_values("acquisition_utc").to_dict("records"):
        item = str(scene["item_id"])
        acquisition = str(scene.get("acquisition_utc", ""))
        methods = grouped.get(item, {})
        all_rows = sorted(set().union(*(set(v) for v in methods.values()))) if methods else []
        row_maps = {tol: [] for tol in TOLERANCES_M}
        consensus_30 = []
        otsu_available = otsu_discordant_100 = 0
        overlap_rows = 0
        for row in all_rows:
            values = {m: xy for m, mapping_ in methods.items() if (xy := mapping_.get(row)) is not None}
            if len(values) < 2:
                continue
            overlap_rows += 1
            pairs = [(abs(a[1][0]-b[1][0]), a[0], b[0]) for a,b in combinations(values.items(), 2)]
            best_sep, m1, m2 = min(pairs)
            for tol in TOLERANCES_M:
                if best_sep <= tol:
                    row_maps[tol].append((row, values, best_sep, m1, m2))
            if "NDWI_Otsu" in values:
                others = [abs(values["NDWI_Otsu"][0]-xy[0]) for m,xy in values.items() if m != "NDWI_Otsu"]
                if others:
                    otsu_available += 1
                    if min(others) > 100:
                        otsu_discordant_100 += 1
            if best_sep <= CONSENSUS_TOLERANCE_M:
                if len(values) >= 3 and max(v[0] for v in values.values())-min(v[0] for v in values.values()) <= CONSENSUS_TOLERANCE_M:
                    x = float(np.median([v[0] for v in values.values()]))
                    y = float(np.median([v[1] for v in values.values()]))
                    pair_label = "+".join(sorted(values))
                    sep = float(max(v[0] for v in values.values())-min(v[0] for v in values.values()))
                else:
                    x = float((values[m1][0]+values[m2][0])/2)
                    y = float((values[m1][1]+values[m2][1])/2)
                    pair_label = "+".join(sorted((m1,m2)))
                    sep = float(best_sep)
                consensus_30.append((row,x,y,pair_label,sep))

        rec = {
            "item_id":item, "acquisition_utc":acquisition,
            "event_role_assignments":len(role_map.get(item,[])),
            "method_pairs_available_rows":overlap_rows,
            "otsu_rows_compared":otsu_available,
            "otsu_rows_over_100m_from_nearest_other_method":otsu_discordant_100,
            "otsu_discordant_fraction":otsu_discordant_100/otsu_available if otsu_available else np.nan,
            "candidate_status":"METHODS_AGREE" if consensus_30 else ("NO_METHOD_AGREEMENT" if overlap_rows else "NO_PAIRED_CANDIDATES")
        }
        for tol in TOLERANCES_M:
            rec[f"rows_agree_within_{tol}m"] = len(row_maps[tol])
            rec[f"fraction_paired_rows_agree_within_{tol}m"] = len(row_maps[tol])/overlap_rows if overlap_rows else np.nan
        rec["consensus_30m_rows"] = len(consensus_30)
        rec["consensus_30m_fraction_of_paired_rows"] = len(consensus_30)/overlap_rows if overlap_rows else np.nan

        current=[]
        chunks=[]
        for pt in consensus_30:
            if current and pt[0]-current[-1][0] > MAX_ROW_GAP+1:
                if len(current)>=MIN_SEGMENT_ROWS: chunks.append(current)
                current=[]
            current.append(pt)
        if len(current)>=MIN_SEGMENT_ROWS: chunks.append(current)
        rec["consensus_30m_segments"] = len(chunks)
        scene_rows.append(rec)

        scene_roles = role_map.get(item) or [{"event_id":"","role":"UNASSIGNED","gap_hours_from_event_boundary":None}]
        for role in scene_roles:
            for seg_i, chunk in enumerate(chunks):
                line_coords = [to_ll.transform(pt[1],pt[2]) for pt in chunk]
                line_ll = LineString(line_coords)
                for pt in chunk:
                    position_records.append({
                        "item_id":item,"acquisition_utc":acquisition,
                        "event_id":role["event_id"],"event_role":role["role"],
                        "gap_hours_from_event_boundary":role["gap_hours_from_event_boundary"],
                        "row":int(pt[0]),"easting_utm29_m":float(pt[1]),"northing_utm29_m":float(pt[2]),
                        "agreement_tolerance_m":CONSENSUS_TOLERANCE_M,"pair_separation_m":float(pt[4]),
                        "methods_contributing":pt[3],"segment_id":seg_i,
                        "status":"provisional_candidate_not_validated"
                    })
                consensus_features.append({"type":"Feature","geometry":mapping(line_ll),"properties":{
                    "item_id":item,"acquisition_utc":acquisition,
                    "event_id":role["event_id"],"event_role":role["role"],
                    "gap_hours_from_event_boundary":role["gap_hours_from_event_boundary"],
                    "method":"rowwise_multimethod_consensus","agreement_tolerance_m":CONSENSUS_TOLERANCE_M,
                    "segment_id":seg_i,"n_rows":len(chunk),"start_row":int(chunk[0][0]),"end_row":int(chunk[-1][0]),
                    "mean_pair_separation_m":float(np.mean([pt[4] for pt in chunk])),
                    "methods_contributing":";".join(sorted(set(m for pt in chunk for m in pt[3].split("+")))),
                    "status":"provisional_candidate_not_validated"
                }})

    summary = pd.DataFrame(scene_rows).sort_values("acquisition_utc")
    summary_path = OUT / "s2_candidate_method_agreement_by_scene.csv"
    summary.to_csv(summary_path,index=False,encoding="utf-8-sig")
    line_path = OUT / "s2_candidate_method_consensus_30m_WGS84.geojson"
    line_path.write_text(json.dumps({"type":"FeatureCollection","features":consensus_features},ensure_ascii=False),encoding="utf-8")
    positions_path = OUT / "s2_candidate_method_consensus_30m_positions.csv"
    pd.DataFrame(position_records).to_csv(positions_path,index=False,encoding="utf-8-sig")
    note = f"""Sentinel-2 candidate method-agreement audit

Inputs: {POINTS}; accepted scene inventory: {SCENES}; event roles: {ROLES}
Scene-level table: {summary_path}
Provisional consensus line: {line_path}
Row-level projected positions for transect/event pairing: {positions_path}

The audit compares row-wise candidate boundary positions from NDWI > 0, scene-specific NDWI Otsu, and SCL water. Pairwise agreement is summarized at 10, 20, 30, 50, and 100 m. The separately exported 30 m consensus includes a row only when at least two available methods lie within 30 m; when all three agree, their median position is used, otherwise the midpoint of the closest agreeing pair is used. Segments require at least {MIN_SEGMENT_ROWS} rows and bridge no more than {MAX_ROW_GAP} missing rows. Each segment is linked to its accepted event and pre/post role where available.

This is a transparent screening rule for method agreement, not an independently calibrated accuracy threshold. SCL and NDWI are derived from the same Sentinel-2 acquisition and are not independent observations. The consensus lines remain provisional optical waterline candidates; they are not validated shorelines or measurements of storm-driven beach change. Use the tolerance-sensitivity columns and scene QA panels before any event-response model. Scenes with no candidate points or no methods agreeing remain in the CSV and must not be interpreted as absence of a shoreline.
"""
    (OUT/"method_agreement_interpretation_FR.txt").write_text(note,encoding="utf-8")
    result = {
        "accepted_scenes":int(len(scenes)),
        "scenes_with_candidate_points":int(sum(bool(grouped.get(str(item))) for item in scenes["item_id"])),
        "scenes_with_consensus_segments":int((summary.consensus_30m_segments>0).sum()),
        "scenes_without_any_consensus_segment":int((summary.consensus_30m_segments==0).sum()),
        "consensus_segments":int(len(consensus_features)),
        "consensus_rows":int(summary.consensus_30m_rows.sum()),
        "tolerances_m":list(TOLERANCES_M),
        "primary_candidate_tolerance_m":CONSENSUS_TOLERANCE_M,
        "outputs":{"scene_table":str(summary_path),"consensus_geojson":str(line_path),"consensus_positions_csv":str(positions_path)}
    }
    (OUT/"method_agreement_summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print("Multi-event S2 candidate method-agreement audit complete; source imagery and original candidates were read only.")
    print(f"Accepted scenes: {len(scenes)}; scenes with candidate points: {result['scenes_with_candidate_points']}")
    print(f"Scenes with provisional 30 m consensus segments: {result['scenes_with_consensus_segments']}; without: {result['scenes_without_any_consensus_segment']}")
    print(f"Consensus rows/segments: {result['consensus_rows']}/{result['consensus_segments']}")
    print(f"Scene table: {summary_path}")
    print(f"Provisional consensus GeoJSON: {line_path}")
    print("Consensus is a candidate screening product, not shoreline validation.")

if __name__ == "__main__":
    main()


