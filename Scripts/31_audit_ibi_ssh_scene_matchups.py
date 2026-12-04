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
SSH = ROOT / "Data/Raw/Forcing/IBI_ssh_Anza_scene_times_hourly_expanded.nc"
REVIEW = ROOT / "Results/QC/Event_Scenes/Visual_Review/event_scene_visual_review_template.csv"
S2_POSITIONS = ROOT / "Results/QC/Event_Scenes/S2_Candidate_Waterlines/Method_Agreement/s2_candidate_method_consensus_30m_positions.csv"
OUT = ROOT / "Results/Tables/Storm_Events/Scene_SeaLevel_Context"
AOI_CENTER = (-9.675, 30.45)
MIN_VALID_FRACTION = 0.95
MAX_NEAREST_TIME_GAP_MIN = 30.0
MAX_NODES = 3


def find_name(ds: xr.Dataset, names: tuple[str, ...]) -> str:
    for name in names:
        if name in ds.coords or name in ds.variables:
            return name
    raise SystemExit(f"Could not identify coordinate: {names}")


def scene_inventory() -> pd.DataFrame:
    review = pd.read_csv(REVIEW, low_memory=False)
    s1 = review[(review.sensor.astype(str).str.upper() == "S1") &
                (review.visual_decision_ACCEPT_REJECT.astype(str).str.upper() == "ACCEPT")].copy()
    s1_rows = pd.DataFrame({
        "sensor": "S1", "item_id": s1.item_id.astype(str), "acquisition_utc": s1.acquisition_utc.astype(str),
        "event_id": s1.event_id.astype(str), "event_role": s1.role.astype(str).str.upper(),
        "boundary_gap_hours": pd.to_numeric(s1.hours_from_event_peak, errors="coerce"),
    })
    s2 = pd.read_csv(S2_POSITIONS, low_memory=False)
    s2_rows = s2.groupby(["item_id", "acquisition_utc", "event_id", "event_role"], as_index=False).agg(
        consensus_scanlines=("row", "size"), boundary_gap_hours=("gap_hours_from_event_boundary", "median")
    )
    s2_rows["sensor"] = "S2"
    s2_rows = s2_rows.rename(columns={"event_role": "event_role"})
    scenes = pd.concat([
        s1_rows[["sensor", "item_id", "acquisition_utc", "event_id", "event_role", "boundary_gap_hours"]],
        s2_rows[["sensor", "item_id", "acquisition_utc", "event_id", "event_role", "boundary_gap_hours"]],
    ], ignore_index=True).drop_duplicates(["sensor", "item_id", "event_id", "event_role"])
    scenes["acquisition_utc"] = pd.to_datetime(scenes.acquisition_utc, utc=True)
    return scenes


def main() -> None:
    if not SSH.exists():
        raise SystemExit("Run Script 30 with --download before the SSH support audit.")
    if not REVIEW.exists() or not S2_POSITIONS.exists():
        raise SystemExit("Reviewed S1 and S2 candidate scene tables are required.")
    scenes = scene_inventory()
    with xr.open_dataset(SSH) as ds:
        tname = find_name(ds, ("time", "valid_time", "t"))
        latname = find_name(ds, ("latitude", "lat", "y"))
        lonname = find_name(ds, ("longitude", "lon", "x"))
        if "zos" not in ds.data_vars:
            raise SystemExit("NetCDF does not contain zos.")
        times = pd.to_datetime(ds[tname].values, utc=True)
        lat = np.asarray(ds[latname].values, dtype=float)
        lon = np.asarray(ds[lonname].values, dtype=float)
        da = ds["zos"]
        spatial_dims = [dim for dim in da.dims if dim != tname]
        if len(spatial_dims) != 2:
            raise SystemExit(f"Expected two spatial dimensions; found {spatial_dims}.")
        if lat.ndim == lon.ndim == 1:
            lon_grid, lat_grid = np.meshgrid(lon, lat)
        elif lat.ndim == lon.ndim == 2 and lat.shape == lon.shape:
            lat_grid, lon_grid = lat, lon
        else:
            raise SystemExit("Latitude/longitude grid coordinates have incompatible shapes.")
        zos = da.transpose(tname, *spatial_dims).load().to_masked_array(copy=True).filled(np.nan).astype(np.float32)
        if zos.shape[1:] != lat_grid.shape:
            raise SystemExit(f"SSH array grid {zos.shape[1:]} does not match coordinates {lat_grid.shape}.")
        valid_fraction = np.isfinite(zos).mean(axis=0)
        dx = (lon_grid - AOI_CENTER[0]) * 111.32 * np.cos(np.deg2rad(AOI_CENTER[1]))
        dy = (lat_grid - AOI_CENTER[1]) * 111.32
        distance = np.hypot(dx, dy)
        wet = np.isfinite(valid_fraction) & (valid_fraction >= MIN_VALID_FRACTION)
        if not wet.any():
            raise SystemExit("No wet SSH cells meet the valid-data support threshold.")
        candidate_flat = np.flatnonzero(wet.ravel())
        ordered = candidate_flat[np.argsort(distance.ravel()[candidate_flat])][:MAX_NODES]
        nodes = []
        for rank, flat in enumerate(ordered, start=1):
            iy, ix = np.unravel_index(int(flat), distance.shape)
            series = zos[:, iy, ix]
            mean_ssh = float(np.nanmean(series))
            nodes.append({
                "rank": rank, "iy": int(iy), "ix": int(ix), "longitude": float(lon_grid[iy, ix]),
                "latitude": float(lat_grid[iy, ix]), "distance_km": float(distance[iy, ix]),
                "valid_fraction": float(valid_fraction[iy, ix]), "period_mean_zos_m": mean_ssh,
                "zos_series": series,
            })
        units = str(ds["zos"].attrs.get("units", ""))
        standard_name = str(ds["zos"].attrs.get("standard_name", ""))
        file_attrs = {str(k): str(v) for k, v in ds.attrs.items()}

    rows = []
    for scene in scenes.itertuples(index=False):
        t = pd.Timestamp(scene.acquisition_utc)
        ti = int(np.argmin(np.abs(times.asi8 - t.value)))
        signed_gap_min = float((times[ti] - t).total_seconds() / 60.0)
        for node in nodes:
            value = float(node["zos_series"][ti])
            rows.append({
                "sensor": scene.sensor, "item_id": scene.item_id, "event_id": scene.event_id,
                "event_role": scene.event_role, "boundary_gap_hours": scene.boundary_gap_hours,
                "acquisition_utc": t.isoformat(), "model_valid_time_utc": times[ti].isoformat(),
                "nearest_hour_signed_gap_min": signed_gap_min,
                "time_match_within_half_hour": abs(signed_gap_min) <= MAX_NEAREST_TIME_GAP_MIN,
                "wet_cell_rank": node["rank"], "cell_longitude": node["longitude"],
                "cell_latitude": node["latitude"], "cell_distance_from_AOI_center_km": node["distance_km"],
                "cell_valid_fraction": node["valid_fraction"], "zos_model_m": value,
                "zos_relative_to_period_mean_m": value - node["period_mean_zos_m"],
                "period_mean_zos_m_not_local_datum": node["period_mean_zos_m"],
                "units": units, "standard_name": standard_name,
            })
    matchups = pd.DataFrame(rows)
    nearest = matchups[matchups.wet_cell_rank == 1].copy()
    pairs = []
    for (sensor, event), group in nearest.groupby(["sensor", "event_id"], sort=True):
        pre = group[group.event_role.astype(str).str.upper().str.endswith("PRE")]
        post = group[group.event_role.astype(str).str.upper().str.endswith("POST")]
        if pre.empty or post.empty:
            continue
        pre_gaps = pd.to_numeric(pre.boundary_gap_hours, errors="coerce").abs().fillna(np.inf)
        post_gaps = pd.to_numeric(post.boundary_gap_hours, errors="coerce").abs().fillna(np.inf)
        pre = pre.iloc[int(np.argmin(pre_gaps.to_numpy(dtype=float)))]
        post = post.iloc[int(np.argmin(post_gaps.to_numpy(dtype=float)))]
        pairs.append({
            "sensor": sensor, "event_id": event, "pre_scene": pre.item_id, "post_scene": post.item_id,
            "pre_acquisition_utc": pre.acquisition_utc, "post_acquisition_utc": post.acquisition_utc,
            "image_interval_days": (pd.Timestamp(post.acquisition_utc) - pd.Timestamp(pre.acquisition_utc)).total_seconds() / 86400,
            "pre_model_zos_m": pre.zos_model_m, "post_model_zos_m": post.zos_model_m,
            "post_minus_pre_zos_m_nearest_wet_cell": post.zos_model_m - pre.zos_model_m,
            "pre_period_relative_anomaly_m": pre.zos_relative_to_period_mean_m,
            "post_period_relative_anomaly_m": post.zos_relative_to_period_mean_m,
            "post_minus_pre_relative_anomaly_m": post.zos_relative_to_period_mean_m - pre.zos_relative_to_period_mean_m,
            "nearest_wet_cell_distance_km": pre.cell_distance_from_AOI_center_km,
            "interpretation": "regional model context only; not corrected shoreline displacement or gauge validation",
        })
    pair_df = pd.DataFrame(pairs)

    OUT.mkdir(parents=True, exist_ok=True)
    scene_path = OUT / "accepted_scene_ibi_ssh_wet_cells.csv"
    pair_path = OUT / "event_prepost_ibi_ssh_relative_anomalies.csv"
    node_path = OUT / "ibi_ssh_wet_cell_support.csv"
    matchups.to_csv(scene_path, index=False, encoding="utf-8-sig")
    pair_df.to_csv(pair_path, index=False, encoding="utf-8-sig")
    pd.DataFrame([{k: v for k, v in n.items() if k not in {"iy", "ix", "zos_series"}} for n in nodes]).to_csv(node_path, index=False, encoding="utf-8-sig")

    fig, ax = plt.subplots(figsize=(10, 5.5), constrained_layout=True)
    for sensor, color, marker in (("S1", "#366b8c", "o"), ("S2", "#d07b31", "s")):
        sub = nearest[nearest.sensor == sensor].copy()
        sub["acquisition_utc"] = pd.to_datetime(sub.acquisition_utc, utc=True)
        ax.scatter(sub.acquisition_utc, sub.zos_relative_to_period_mean_m, s=30, alpha=.78, color=color, marker=marker, label=f"{sensor} scene")
    ax.axhline(0, color="black", lw=.9, ls="--")
    ax.set_xlabel("Scene acquisition time (UTC)")
    ax.set_ylabel("IBI SSH anomaly relative to subset-period mean (m)")
    ax.set_title("Regional model sea-level anomalies at reviewed scene times")
    ax.grid(alpha=.2)
    ax.legend(frameon=False)
    fig.text(.5, -.01, "Nearest wet model cell; relative model context only. Not a local gauge, datum tie, or shoreline correction.", ha="center", fontsize=8)
    png = OUT / "Figure_scene_ibi_ssh_relative_anomalies.png"
    pdf = OUT / "Figure_scene_ibi_ssh_relative_anomalies.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    metadata = {
        "input": str(SSH), "time_count": int(len(times)), "start_utc": times.min().isoformat(),
        "end_utc": times.max().isoformat(), "variable": "zos", "units": units,
        "standard_name": standard_name, "valid_cell_threshold": MIN_VALID_FRACTION,
        "scene_roles": int(len(scenes)), "wet_cells_selected": int(len(nodes)),
        "wet_cells": [{k: v for k, v in n.items() if k not in {"iy", "ix", "zos_series"}} for n in nodes],
        "nearest_hour_max_abs_gap_min": float(nearest.nearest_hour_signed_gap_min.abs().max()),
        "events_with_prepost_by_sensor": int(len(pair_df)), "period_mean_scope": "mean over downloaded subset period at each selected grid cell",
        "method": "Nearest valid hourly zos at the three closest cells with >=95% time support; anomalies are cell-specific zos minus the mean over the downloaded period.",
        "limitations": "Regional model only; cell spacing cannot resolve the surf zone; no local tide-gauge validation, datum tie, setup/runup correction, or shoreline correction.",
        "global_attributes": file_attrs,
        "outputs": {"scene_matchups": str(scene_path), "prepost": str(pair_path), "wet_cell_support": str(node_path), "figure_png": str(png), "figure_pdf": str(pdf)},
    }
    (OUT / "ibi_ssh_scene_matchup_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    (OUT / "interpretation_limits_FR.txt").write_text(
        "Le fichier IBI zos donne une hauteur de surface marine modélisée au-dessus du géoïde. L'anomalie de ce traitement est définie relativement à la moyenne temporelle de la cellule sur la période du sous-ensemble; cette opération retire une constante locale, mais ne réalise ni raccordement à un zéro hydrographique ou national, ni validation marégraphique. Le point le plus proche est une cellule régionale à environ 2 km de l'emprise. Les autres cellules servent uniquement à évaluer la sensibilité spatiale. Le modèle ne résout pas la zone de déferlement et ne fournit aucune correction de setup/runup ou de position de la waterline. Les différences pré/post ne constituent pas des déplacements côtiers.\n",
        encoding="utf-8",
    )
    print("Read-only IBI SSH support and scene-time anomaly audit complete.")
    print(f"Coverage: {times.min()} to {times.max()} UTC; scene roles: {len(scenes)}")
    print(f"Wet cells meeting >=95% temporal support: {len(nodes)}; nearest wet-cell distance: {nodes[0]['distance_km']:.2f} km")
    print(f"Maximum absolute nearest-hour offset: {nearest.nearest_hour_signed_gap_min.abs().max():.1f} min; pre/post event contexts: {len(pair_df)}")
    print(f"Scene table: {scene_path}")
    print(f"Pre/post model context: {pair_path}")
    print(f"Figure: {pdf}")
    print("Model anomalies are contextual only; no waterline correction or datum validation was performed.")


if __name__ == "__main__":
    main()
