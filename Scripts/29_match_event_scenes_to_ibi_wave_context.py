from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
WAVE = ROOT / "Data/Raw/Forcing/IBI_waves_Anza_hourly.nc"
REVIEW = ROOT / "Results/QC/Event_Scenes/Visual_Review/event_scene_visual_review_template.csv"
S2_POSITIONS = ROOT / "Results/QC/Event_Scenes/S2_Candidate_Waterlines/Method_Agreement/s2_candidate_method_consensus_30m_positions.csv"
OUT = ROOT / "Results/Tables/Storm_Events/Scene_Wave_Context"
AOI_CENTER = (-9.675, 30.45)
VARS = ("VHM0", "VTPK", "VMDR")


def coord_name(ds: xr.Dataset, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        if name in ds.coords or name in ds.variables:
            return name
    raise SystemExit(f"Could not find coordinate among {candidates}")


def main() -> None:
    if not WAVE.exists():
        raise SystemExit(f"Missing IBI wave subset: {WAVE}")
    if not REVIEW.exists() or not S2_POSITIONS.exists():
        raise SystemExit("Run the scene review and S2 method-agreement stages first.")

    review = pd.read_csv(REVIEW, low_memory=False)
    s1 = review[(review.sensor.astype(str).str.upper() == "S1") &
                (review.visual_decision_ACCEPT_REJECT.astype(str).str.upper() == "ACCEPT")].copy()
    s1_rows = pd.DataFrame({
        "sensor": "S1", "item_id": s1.item_id.astype(str),
        "acquisition_utc": s1.acquisition_utc.astype(str),
        "event_id": s1.event_id.astype(str), "event_role": s1.role.astype(str).str.upper(),
        "boundary_gap_hours": pd.to_numeric(s1.hours_from_event_peak, errors="coerce"),
    })
    s2 = pd.read_csv(S2_POSITIONS, low_memory=False)
    s2_rows = s2.groupby(["item_id", "acquisition_utc", "event_id", "event_role"], as_index=False).agg(
        consensus_scanlines=("row", "size"),
        boundary_gap_hours=("gap_hours_from_event_boundary", "median"),
    )
    s2_rows["sensor"] = "S2"
    scene_rows = pd.concat([
        s1_rows[["sensor", "item_id", "acquisition_utc", "event_id", "event_role", "boundary_gap_hours"]],
        s2_rows[["sensor", "item_id", "acquisition_utc", "event_id", "event_role", "boundary_gap_hours"]],
    ], ignore_index=True).drop_duplicates(["sensor", "item_id", "event_id", "event_role"])
    scene_rows["acquisition_utc"] = pd.to_datetime(scene_rows.acquisition_utc, utc=True)

    with xr.open_dataset(WAVE) as ds:
        tname = coord_name(ds, ("time", "valid_time", "t"))
        latname = coord_name(ds, ("latitude", "lat", "y"))
        lonname = coord_name(ds, ("longitude", "lon", "x"))
        missing = [v for v in VARS if v not in ds.data_vars]
        if missing:
            raise SystemExit(f"Missing expected wave variables: {missing}")
        times = pd.to_datetime(ds[tname].values, utc=True)
        lat = np.asarray(ds[latname].values, dtype=float)
        lon = np.asarray(ds[lonname].values, dtype=float)
        if lat.ndim == lon.ndim == 1:
            lon_grid, lat_grid = np.meshgrid(lon, lat)
            ydim, xdim = ds[latname].dims[0], ds[lonname].dims[0]
            spatial_dims = (ydim, xdim)
        elif lat.shape == lon.shape and lat.ndim == 2:
            lat_grid, lon_grid = lat, lon
            spatial_dims = ds[latname].dims
        else:
            raise SystemExit("IBI latitude/longitude grid coordinates have unsupported shapes.")
        dx = (lon_grid - AOI_CENTER[0]) * 111.32 * np.cos(np.deg2rad(AOI_CENTER[1]))
        dy = (lat_grid - AOI_CENTER[1]) * 111.32
        distance = np.hypot(dx, dy)
        flat_order = np.argsort(distance.ravel())[:2]
        nodes = []
        for rank, flat in enumerate(flat_order, start=1):
            iy, ix = np.unravel_index(int(flat), distance.shape)
            idx = {spatial_dims[0]: int(iy), spatial_dims[1]: int(ix)}
            nodes.append({"rank": rank, "iy": int(iy), "ix": int(ix), "indexers": idx,
                          "longitude": float(lon_grid[iy, ix]), "latitude": float(lat_grid[iy, ix]),
                          "distance_km": float(distance[iy, ix])})
        arrays = {}
        for var in VARS:
            arrays[var] = ds[var].transpose(tname, *spatial_dims).load().to_masked_array(copy=True).filled(np.nan).astype(float)
        ds_attrs = {str(k): str(v) for k, v in ds.attrs.items()}
        variable_units = {v: str(ds[v].attrs.get("units", "")) for v in VARS}

    matchup_rows: list[dict[str, object]] = []
    for rec in scene_rows.itertuples(index=False):
        t = pd.Timestamp(rec.acquisition_utc)
        ti = int(np.argmin(np.abs(times.asi8 - t.value)))
        signed_minutes = float((times[ti] - t).total_seconds() / 60.0)
        for node in nodes:
            iy, ix = node["iy"], node["ix"]
            row = {
                "sensor": rec.sensor, "item_id": rec.item_id, "acquisition_utc": t.isoformat(),
                "event_id": rec.event_id, "event_role": rec.event_role,
                "boundary_gap_hours": float(rec.boundary_gap_hours) if pd.notna(rec.boundary_gap_hours) else np.nan,
                "wave_valid_time_utc": times[ti].isoformat(), "nearest_hour_signed_gap_min": signed_minutes,
                "grid_rank": node["rank"], "grid_longitude": node["longitude"], "grid_latitude": node["latitude"],
                "distance_from_AOI_center_km_approx": node["distance_km"],
            }
            for var in VARS:
                row[f"{var}_nearest_hour"] = float(arrays[var][ti, iy, ix]) if np.isfinite(arrays[var][ti, iy, ix]) else np.nan
                row[f"{var}_units"] = variable_units[var]
            matchup_rows.append(row)
    matchups = pd.DataFrame(matchup_rows)
    nearest = matchups[matchups.grid_rank == 1].copy()

    prepost_rows: list[dict[str, object]] = []
    for (sensor, event), g in nearest.groupby(["sensor", "event_id"], sort=True):
        pre = g[g.event_role.astype(str).str.upper().str.endswith("PRE")]
        post = g[g.event_role.astype(str).str.upper().str.endswith("POST")]
        if pre.empty or post.empty:
            continue
        pre_gap = pd.to_numeric(pre.boundary_gap_hours, errors="coerce").abs().fillna(np.inf)
        post_gap = pd.to_numeric(post.boundary_gap_hours, errors="coerce").abs().fillna(np.inf)
        pre = pre.iloc[int(np.argmin(pre_gap.to_numpy(dtype=float)))]
        post = post.iloc[int(np.argmin(post_gap.to_numpy(dtype=float)))]
        row = {"sensor": sensor, "event_id": event,
               "pre_scene": pre.item_id, "post_scene": post.item_id,
               "pre_acquisition_utc": pre.acquisition_utc, "post_acquisition_utc": post.acquisition_utc,
               "image_interval_days": (pd.Timestamp(post.acquisition_utc) - pd.Timestamp(pre.acquisition_utc)).total_seconds() / 86400,
               "pre_wave_valid_time_utc": pre.wave_valid_time_utc, "post_wave_valid_time_utc": post.wave_valid_time_utc,
               "pre_grid_distance_km": pre.distance_from_AOI_center_km_approx,
               "post_grid_distance_km": post.distance_from_AOI_center_km_approx,
               "prepost_wave_context_not_shoreline_correction": True}
        for var in VARS:
            row[f"pre_{var}"] = pre[f"{var}_nearest_hour"]
            row[f"post_{var}"] = post[f"{var}_nearest_hour"]
            row[f"post_minus_pre_{var}"] = post[f"{var}_nearest_hour"] - pre[f"{var}_nearest_hour"]
        if np.isfinite(row.get("pre_VMDR", np.nan)) and np.isfinite(row.get("post_VMDR", np.nan)):
            row["post_minus_pre_VMDR_circular_deg"] = ((row["post_VMDR"] - row["pre_VMDR"] + 180.0) % 360.0) - 180.0
        else:
            row["post_minus_pre_VMDR_circular_deg"] = np.nan
        prepost_rows.append(row)

    OUT.mkdir(parents=True, exist_ok=True)
    match_path = OUT / "accepted_scene_ibi_wave_nearest_hour_two_nodes.csv"
    pair_path = OUT / "event_prepost_wave_context.csv"
    matchups.to_csv(match_path, index=False, encoding="utf-8-sig")
    prepost = pd.DataFrame(prepost_rows)
    prepost.to_csv(pair_path, index=False, encoding="utf-8-sig")

    fig, ax = plt.subplots(figsize=(11, 5.5), constrained_layout=True)
    for sensor, color, marker in (("S1", "#366b8c", "o"), ("S2", "#d07b31", "s")):
        sub = nearest[nearest.sensor == sensor].copy()
        sub["acquisition_utc"] = pd.to_datetime(sub.acquisition_utc, utc=True)
        ax.scatter(sub.acquisition_utc, sub.VHM0_nearest_hour, s=28, alpha=.75, color=color, marker=marker, label=f"{sensor} scene acquisition")
    ax.set_xlabel("Scene acquisition time (UTC)")
    ax.set_ylabel("IBI significant wave height, nearest hourly value (m)")
    ax.set_title("Regional wave conditions at reviewed image acquisition times")
    ax.grid(alpha=.2)
    ax.legend(frameon=False)
    fig.text(.5, -.01, "IBI is regional wave context, not local surf-zone forcing; points do not correct shoreline candidates for setup or runup.", ha="center", fontsize=8)
    png = OUT / "Figure_scene_acquisition_wave_context.png"
    pdf = OUT / "Figure_scene_acquisition_wave_context.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    metadata = {
        "wave_file": str(WAVE), "time_steps": int(len(times)),
        "coverage_start_utc": times.min().isoformat(), "coverage_end_utc": times.max().isoformat(),
        "reviewed_unique_scene_roles": int(len(scene_rows)),
        "unique_sensor_event_pairs_with_prepost": int(len(prepost)),
        "nodes": [{k: v for k, v in n.items() if k not in {"indexers", "iy", "ix"}} for n in nodes],
        "variables_units": variable_units, "dataset_attributes": ds_attrs,
        "method": "Nearest hourly IBI wave values at the two grid nodes closest to the configured AOI center; no temporal or spatial interpolation.",
        "interpretation": "Regional reanalysis context only; not a local gauge, surf-zone observation, setup/runup correction, or shoreline validation.",
        "outputs": {"scene_matchups": str(match_path), "prepost_context": str(pair_path), "figure_png": str(png), "figure_pdf": str(pdf)},
    }
    (OUT / "scene_wave_context_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    (OUT / "interpretation_limits_FR.txt").write_text(
        "Les variables de houle IBI sont des valeurs horaires de réanalyse régionale extraites aux deux nœuds les plus proches de l'emprise. Le nœud le plus proche est à environ 1 km selon la distance plane approximative. Le tableau signale l'écart temporel à l'heure du modèle. Aucun transfert vers le déferlement, aucune correction du setup/runup, aucune prédiction de marée ni correction de waterline n'est réalisée. Les différences de houle entre acquisitions décrivent le contexte d'observation, pas la cause d'un déplacement de candidat.\n",
        encoding="utf-8",
    )
    print("Reviewed-scene IBI wave-context matchup complete; source wave NetCDF and scene tables were read only.")
    print(f"Unique scene roles: {len(scene_rows)}; nearest/second-node rows: {len(matchups)}; pre/post pairs: {len(prepost)}")
    print(f"Scene matchups: {match_path}")
    print(f"Pre/post context: {pair_path}")
    print(f"Figure: {png} and PDF")
    print("These are regional-forcing context values, not shoreline corrections or storm-impact estimates.")


if __name__ == "__main__":
    main()
