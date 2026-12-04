from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr
from scipy.stats import spearmanr
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change"
PAIR_FILE = BASE / "s2_event_pre_post_candidate_displacement_summary.csv"
ROLES = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration/accepted_multievent_s2_event_role_assignments.csv"
WAVE = ROOT / "Data/Raw/Forcing/IBI_waves_Anza_hourly.nc"
SSH = ROOT / "Data/Raw/Forcing/IBI_ssh_Anza_scene_times_hourly_expanded.nc"
OUT = BASE / "Hydrodynamic_Context"
CENTER_LON, CENTER_LAT = -9.675, 30.45
SSH_MIN_VALID_FRACTION = 0.95
MAX_TIME_OFFSET_MIN = 30.0


def get_coord(ds: xr.Dataset, names: tuple[str, ...]) -> str:
    for name in names:
        if name in ds.coords or name in ds.variables:
            return name
    raise SystemExit(f"Missing coordinate from {names}")


def read_grid(path: Path, variables: tuple[str, ...], min_valid_fraction: float = 0.0):
    with xr.open_dataset(path) as ds:
        tname = get_coord(ds, ("time", "valid_time", "t"))
        latname = get_coord(ds, ("latitude", "lat", "y"))
        lonname = get_coord(ds, ("longitude", "lon", "x"))
        if latname not in ds.coords or lonname not in ds.coords:
            raise SystemExit(f"Expected coordinates {latname}/{lonname} in {path.name}")
        times = pd.to_datetime(ds[tname].values, utc=True)
        lat = np.asarray(ds[latname].values, dtype=float)
        lon = np.asarray(ds[lonname].values, dtype=float)
        if lat.ndim == lon.ndim == 1:
            lon_grid, lat_grid = np.meshgrid(lon, lat)
            spatial_dims = (ds[latname].dims[0], ds[lonname].dims[0])
        elif lat.ndim == lon.ndim == 2 and lat.shape == lon.shape:
            lat_grid, lon_grid = lat, lon
            spatial_dims = ds[latname].dims
        else:
            raise SystemExit(f"Unsupported coordinate geometry in {path.name}")
        dx = (lon_grid - CENTER_LON) * 111.32 * np.cos(np.deg2rad(CENTER_LAT))
        dy = (lat_grid - CENTER_LAT) * 111.32
        distance = np.hypot(dx, dy)
        data = {}
        for name in variables:
            if name not in ds.data_vars:
                raise SystemExit(f"Variable {name} missing from {path.name}")
            arr = ds[name].transpose(tname, *spatial_dims).load().to_masked_array(copy=True).filled(np.nan).astype(np.float32)
            data[name] = arr
        valid_fraction = np.isfinite(next(iter(data.values()))).mean(axis=0)
        valid = valid_fraction >= min_valid_fraction
        inds = np.flatnonzero(valid.ravel())
        if not len(inds):
            raise SystemExit(f"No cells meet valid fraction {min_valid_fraction} in {path.name}")
        order = inds[np.argsort(distance.ravel()[inds])]
        # Three spatial nodes support a transparent regional-grid sensitivity check.
        nodes = []
        for rank, flat in enumerate(order[:3], start=1):
            iy, ix = np.unravel_index(int(flat), distance.shape)
            nodes.append({
                "rank": rank, "iy": int(iy), "ix": int(ix),
                "lon": float(lon_grid[iy, ix]), "lat": float(lat_grid[iy, ix]),
                "distance_km": float(distance[iy, ix]),
                "valid_fraction": float(valid_fraction[iy, ix]),
            })
        attrs = {name: {"units": str(ds[name].attrs.get("units", "")),
                        "standard_name": str(ds[name].attrs.get("standard_name", ""))}
                 for name in variables}
    return times, data, nodes, attrs


def nearest_time(times: pd.DatetimeIndex, timestamp: pd.Timestamp) -> tuple[int, float]:
    idx = int(np.argmin(np.abs(times.asi8 - timestamp.value)))
    return idx, float((times[idx] - timestamp).total_seconds() / 60.0)


def main() -> None:
    for path in (PAIR_FILE, ROLES, WAVE, SSH):
        if not path.exists():
            raise SystemExit(f"Required input missing: {path}")
    OUT.mkdir(parents=True, exist_ok=True)
    pairs = pd.read_csv(PAIR_FILE, low_memory=False)
    pairs = pairs[pairs.status.eq("PAIRED_CANDIDATE_POSITIONS")].copy()
    roles = pd.read_csv(ROLES, low_memory=False)
    role_keys = roles.set_index(["event_id", "role", "item_id"], drop=False)
    scene_requests = {}
    for row in pairs.itertuples(index=False):
        for role, item_col in (("PRE", "pre_supported_scene"), ("POST", "post_supported_scene")):
            item = str(getattr(row, item_col))
            try:
                scene = role_keys.loc[(str(row.event_id), role, item)]
            except KeyError:
                raise SystemExit(f"Selected scene-role not found: {row.event_id} {role} {item}")
            if isinstance(scene, pd.DataFrame):
                scene = scene.iloc[0]
            scene_requests[(str(row.event_id), role)] = {
                "event_id": str(row.event_id), "role": role, "item_id": item,
                "acquisition_utc": str(scene.acquisition_utc),
                "hours_from_event_boundary": float(scene.hours_from_event_boundary),
            }

    wave_times, wave_data, wave_nodes, wave_attrs = read_grid(WAVE, ("VHM0", "VTPK", "VMDR"))
    ssh_times, ssh_data, ssh_nodes, ssh_attrs = read_grid(SSH, ("zos",), SSH_MIN_VALID_FRACTION)

    # Cache each unique product/time match once even when a product is shared by event roles.
    scene_cache = {}
    for key, req in scene_requests.items():
        item = req["item_id"]
        if item in scene_cache:
            continue
        timestamp = pd.to_datetime(req["acquisition_utc"], utc=True)
        wi, wgap = nearest_time(wave_times, timestamp)
        si, sgap = nearest_time(ssh_times, timestamp)
        rec = {
            "item_id": item, "acquisition_utc": timestamp.isoformat(),
            "wave_valid_time_utc": wave_times[wi].isoformat(),
            "wave_nearest_hour_signed_gap_min": wgap,
            "ssh_valid_time_utc": ssh_times[si].isoformat(),
            "ssh_nearest_hour_signed_gap_min": sgap,
        }
        for node in wave_nodes:
            suffix = f"node{node['rank']}"
            rec[f"wave_{suffix}_distance_km"] = node["distance_km"]
            rec[f"wave_{suffix}_longitude"] = node["lon"]
            rec[f"wave_{suffix}_latitude"] = node["lat"]
            for var in ("VHM0", "VTPK", "VMDR"):
                val = wave_data[var][wi, node["iy"], node["ix"]]
                rec[f"{var}_{suffix}"] = float(val) if np.isfinite(val) else np.nan
        for node in ssh_nodes:
            suffix = f"node{node['rank']}"
            value = ssh_data["zos"][si, node["iy"], node["ix"]]
            series = ssh_data["zos"][:, node["iy"], node["ix"]]
            rec[f"ssh_{suffix}_distance_km"] = node["distance_km"]
            rec[f"ssh_{suffix}_longitude"] = node["lon"]
            rec[f"ssh_{suffix}_latitude"] = node["lat"]
            rec[f"ssh_{suffix}_valid_fraction"] = node["valid_fraction"]
            rec[f"zos_{suffix}_model_m"] = float(value) if np.isfinite(value) else np.nan
            rec[f"zos_{suffix}_period_anomaly_m"] = float(value - np.nanmean(series)) if np.isfinite(value) else np.nan
        scene_cache[item] = rec

    scene_rows = []
    for (event_id, role), req in scene_requests.items():
        scene_rows.append({**req, **scene_cache[req["item_id"]]})
    scene_table = pd.DataFrame(scene_rows)
    scene_path = OUT / "multievent_s2_selected_scene_wave_ssh_context.csv"
    scene_table.to_csv(scene_path, index=False, encoding="utf-8-sig")

    role_frame = scene_table.set_index(["event_id", "role"])
    event_rows = []
    for event in pairs.to_dict("records"):
        event_id = str(event["event_id"])
        pre = role_frame.loc[(event_id, "PRE")]
        post = role_frame.loc[(event_id, "POST")]
        rec = {
            **event,
            "pre_wave_time_offset_min": pre.wave_nearest_hour_signed_gap_min,
            "post_wave_time_offset_min": post.wave_nearest_hour_signed_gap_min,
            "pre_ssh_time_offset_min": pre.ssh_nearest_hour_signed_gap_min,
            "post_ssh_time_offset_min": post.ssh_nearest_hour_signed_gap_min,
            "pre_VHM0_m": pre.VHM0_node1,
            "post_VHM0_m": post.VHM0_node1,
            "post_minus_pre_VHM0_m": post.VHM0_node1 - pre.VHM0_node1,
            "pre_VTPK_s": pre.VTPK_node1,
            "post_VTPK_s": post.VTPK_node1,
            "post_minus_pre_VTPK_s": post.VTPK_node1 - pre.VTPK_node1,
            "pre_VMDIR_degrees": pre.VMDR_node1,
            "post_VMDIR_degrees": post.VMDR_node1,
            "post_minus_pre_zos_m_nearest_wet_cell": post.zos_node1_model_m - pre.zos_node1_model_m,
            "pre_zos_period_anomaly_m": pre.zos_node1_period_anomaly_m,
            "post_zos_period_anomaly_m": post.zos_node1_period_anomaly_m,
            "post_minus_pre_zos_period_anomaly_m": post.zos_node1_period_anomaly_m - pre.zos_node1_period_anomaly_m,
            "post_minus_pre_zos_node2_anomaly_m": post.zos_node2_period_anomaly_m - pre.zos_node2_period_anomaly_m,
            "post_minus_pre_zos_node3_anomaly_m": post.zos_node3_period_anomaly_m - pre.zos_node3_period_anomaly_m,
            "post_minus_pre_VHM0_node2_m": post.VHM0_node2 - pre.VHM0_node2,
            "mean_boundary_gap_hours": float(np.nanmean([event["pre_boundary_gap_hours"], event["post_boundary_gap_hours"]])),
            "forcing_match_within_30min": bool(max(abs(pre.wave_nearest_hour_signed_gap_min), abs(post.wave_nearest_hour_signed_gap_min),
                                                   abs(pre.ssh_nearest_hour_signed_gap_min), abs(post.ssh_nearest_hour_signed_gap_min)) <= MAX_TIME_OFFSET_MIN),
            "waterline_metric": "median of 250 m alongshore-block median position differences",
            "forcing_scope": "regional IBI product context; not local tide gauge or surf-zone measurement",
        }
        event_rows.append(rec)
    event_table = pd.DataFrame(event_rows)
    event_path = OUT / "multievent_s2_displacement_wave_ssh_context.csv"
    event_table.to_csv(event_path, index=False, encoding="utf-8-sig")

    metrics = []
    tests = [
        ("IBI relative sea-level anomaly change", "post_minus_pre_zos_period_anomaly_m"),
        ("IBI significant wave height change", "post_minus_pre_VHM0_m"),
        ("Pre/post image interval", "pre_post_scene_interval_days"),
        ("P95 event peak significant wave height", "peak_VHM0_m"),
        ("Hours above seasonal P95 threshold", "hours_above_threshold"),
    ]
    for label, column in tests:
        if column not in event_table.columns:
            continue
        x = pd.to_numeric(event_table[column], errors="coerce")
        y = pd.to_numeric(event_table["median_of_250m_block_medians_m"], errors="coerce")
        valid = x.notna() & y.notna()
        if valid.sum() < 5 or x[valid].nunique() < 2:
            rho = np.nan
        else:
            rho = float(spearmanr(x[valid], y[valid]).statistic)
        metrics.append({"context": label, "variable": column, "n_events": int(valid.sum()), "spearman_rho": rho,
                        "inference": "descriptive only; no p-value or causal interpretation"})
    metrics_df = pd.DataFrame(metrics)
    metrics_path = OUT / "multievent_s2_descriptive_context_associations.csv"
    metrics_df.to_csv(metrics_path, index=False, encoding="utf-8-sig")

    fig, axes = plt.subplots(1, 3, figsize=(14.5, 5.2), constrained_layout=True)
    plot_specs = [
        ("post_minus_pre_zos_period_anomaly_m", "Change in IBI SSH anomaly (m)", "A. Regional sea-level context"),
        ("post_minus_pre_VHM0_m", "Change in IBI Hs (m)", "B. Regional wave context"),
        ("pre_post_scene_interval_days", "Pre/post image interval (days)", "C. Acquisition interval"),
    ]
    disp = pd.to_numeric(event_table["median_of_250m_block_medians_m"], errors="coerce")
    for ax, (column, xlabel, title) in zip(axes, plot_specs):
        x = pd.to_numeric(event_table[column], errors="coerce")
        valid = x.notna() & disp.notna()
        ax.scatter(x[valid], disp[valid], s=34, alpha=.82, color="#247ba0", edgecolor="white", linewidth=.35)
        ax.axhline(0, color="#555555", lw=.9, ls="--")
        if column in ("post_minus_pre_zos_period_anomaly_m", "post_minus_pre_VHM0_m"):
            ax.axvline(0, color="#888888", lw=.8, ls=":")
        rho = float(spearmanr(x[valid], disp[valid]).statistic) if valid.sum() >= 5 and x[valid].nunique() > 1 else np.nan
        rho_text = f"n={int(valid.sum())}; Spearman ρ={rho:.2f}" if np.isfinite(rho) else f"n={int(valid.sum())}; ρ n/a"
        ax.text(.04, .96, rho_text, transform=ax.transAxes, ha="left", va="top", fontsize=8,
                bbox={"boxstyle":"round,pad=.25","fc":"white","ec":"#cccccc","alpha":.9})
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Median pre/post candidate shift (m; positive east/landward)" if ax is axes[0] else "")
        ax.set_title(title, fontsize=10)
        ax.grid(alpha=.2)
    fig.suptitle("Storm-event candidate displacement and regional forcing context", fontsize=13, fontweight="bold")
    fig.text(.5, -.015, "Descriptive associations only. IBI is regional context, not local water level or surf-zone forcing; optical lines are unvalidated candidates.", ha="center", fontsize=8)
    png = OUT / "Figure_multievent_S2_displacement_hydrodynamic_context.png"
    pdf = OUT / "Figure_multievent_S2_displacement_hydrodynamic_context.pdf"
    fig.savefig(png, dpi=240, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    caption = (
        "Figure. Paired pre/post Sentinel-2 candidate-waterline displacement and regional IBI forcing context for events with shared 30 m inter-method consensus positions. "
        "Panel A shows change in sea-surface-height anomaly relative to the temporal mean at the nearest wet grid cell; panel B shows change in significant wave height; panel C shows the interval between selected images. "
        "The 33 events with complete forcing support are shown. Positive displacement denotes eastward (nominally landward) movement under the local transect orientation. Spearman coefficients are descriptive and no p-values are reported. "
        "The IBI fields are regional model context, not local gauge or surf-zone observations; no waterline correction or causal storm-effect estimate is performed."
    )
    (OUT / "Figure_multievent_S2_displacement_hydrodynamic_context_caption_EN.txt").write_text(caption + "\n", encoding="utf-8")
    summary = {
        "events_with_candidate_displacement": int(len(event_table)),
        "events_with_all_primary_context_values": int(event_table[["post_minus_pre_zos_period_anomaly_m", "post_minus_pre_VHM0_m"]].notna().all(axis=1).sum()),
        "events_with_all_forcing_matches_within_30min": int(event_table["forcing_match_within_30min"].sum()),
        "median_image_interval_days": float(event_table["pre_post_scene_interval_days"].median()),
        "wave_nodes_km_from_AOI_center": [float(n["distance_km"]) for n in wave_nodes],
        "SSH_nodes_km_from_AOI_center": [float(n["distance_km"]) for n in ssh_nodes],
        "SSH_node_valid_fractions": [float(n["valid_fraction"]) for n in ssh_nodes],
        "wave_variables": wave_attrs,
        "SSH_variables": ssh_attrs,
        "limitations": [
            "Only events with pre/post candidate positions are analyzed; selection is not random.",
            "IBI wave and sea-level fields are regional model context, not beach-scale forcing or gauge observations.",
            "SSH anomalies are relative to the available period mean at a fixed wet cell, not a local datum.",
            "No shoreline water-level, setup/runup, geolocation, or classification correction is applied.",
            "Associations are descriptive, with no p-values, causal claims, or sediment-flux estimates.",
        ],
        "outputs": {"scene_matchups": str(scene_path), "event_context": str(event_path), "associations": str(metrics_path),
                    "figure_png": str(png), "figure_pdf": str(pdf), "caption_en": str(OUT / "Figure_multievent_S2_displacement_hydrodynamic_context_caption_EN.txt")}
    }
    (OUT / "multievent_s2_wave_ssh_context_metadata.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    notes = (
        "Le tableau apparie par identifiant exact les scènes pré/post sélectionnées pour les 33 événements disposant de positions optiques candidates communes. "
        "VHM0, VTPK et VMDR sont échantillonnés à l’heure la plus proche dans la réanalyse régionale IBI; zos est échantillonné aux trois cellules humides les plus proches avec au moins 95 % de valeurs temporelles finies. "
        "Les anomalies zos sont calculées par rapport à la moyenne temporelle complète de chaque cellule; elles ne sont pas des niveaux absolus par rapport à un zéro hydrographique. "
        "Les appariements de houle et de SSH sont séparés spatialement du rivage et ne décrivent ni le déferlement local ni le setup/runup. "
        "Les associations avec le déplacement optique sont descriptives seulement; elles ne servent pas à corriger les lignes ni à attribuer les différences aux tempêtes."
    )
    (OUT / "interpretation_limits_FR.txt").write_text(notes + "\n", encoding="utf-8")
    print("Multi-event forcing-context matchup complete; source rasters and NetCDF files were read only.")
    print(f"Events with paired candidate shifts/context: {len(event_table)}; all primary forcing fields: {summary['events_with_all_primary_context_values']}")
    print(f"Forcing matches within 30 minutes: {summary['events_with_all_forcing_matches_within_30min']}/{len(event_table)}")
    print(f"Median pre/post image interval: {summary['median_image_interval_days']:.2f} days")
    print(f"Event context: {event_path}")
    print(f"Descriptive associations: {metrics_path}")
    print(f"Figure: {png} and PDF")
    print("Regional IBI context is not a local gauge or surf-zone forcing; correlations are descriptive only.")


if __name__ == "__main__":
    main()

