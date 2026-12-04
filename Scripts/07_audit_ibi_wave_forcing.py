from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "Data/Raw/Forcing/IBI_waves_Anza_hourly.nc"
OUT = ROOT / "Results/QC/Wave_Forcing"


def coordinate_name(ds: xr.Dataset, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        if name in ds.coords or name in ds.variables:
            return name
    raise RuntimeError(f"Could not identify coordinate among: {candidates}")


def main() -> None:
    if not INPUT.exists():
        raise SystemExit("Run Scripts/06_download_ibi_wave_forcing.py --download first.")

    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
    bbox = config["sites"][0]["bbox_wgs84"]
    center_lon = (float(bbox["west"]) + float(bbox["east"])) / 2
    center_lat = (float(bbox["south"]) + float(bbox["north"])) / 2

    with xr.open_dataset(INPUT) as ds:
        time_name = coordinate_name(ds, ("time", "valid_time", "t"))
        lat_name = coordinate_name(ds, ("latitude", "lat", "y"))
        lon_name = coordinate_name(ds, ("longitude", "lon", "x"))
        absent = [v for v in ("VHM0", "VTPK", "VMDR") if v not in ds.data_vars]
        if absent:
            raise SystemExit(f"NetCDF is missing expected variables: {', '.join(absent)}")

        times = pd.to_datetime(ds[time_name].values, utc=True)
        lats = np.asarray(ds[lat_name].values, dtype=float).ravel()
        lons = np.asarray(ds[lon_name].values, dtype=float).ravel()
        summaries = []
        node_rows = []

        # Convert coordinates to a 2-D grid matching VHM0's last two dimensions.
        spatial_dims = [dim for dim in ds["VHM0"].dims if dim != time_name]
        if len(spatial_dims) != 2:
            raise RuntimeError(f"Expected two spatial dimensions in VHM0, got {spatial_dims}")
        hs = (
            ds["VHM0"]
            .transpose(time_name, *spatial_dims)
            .load()
            .to_masked_array(copy=True)
            .filled(np.nan)
            .astype(float)
        )
        finite_counts = np.isfinite(hs).sum(axis=0)
        total_times = int(ds.sizes[time_name])
        lat_values = np.asarray(ds[lat_name].values, dtype=float)
        lon_values = np.asarray(ds[lon_name].values, dtype=float)
        if lat_values.ndim == 1 and lon_values.ndim == 1:
            lon_grid, lat_grid = np.meshgrid(lon_values, lat_values)
        elif lat_values.shape == lon_values.shape:
            lat_grid, lon_grid = lat_values, lon_values
        else:
            raise RuntimeError("Latitude and longitude coordinate shapes are inconsistent.")

        if finite_counts.shape != lat_grid.shape:
            raise RuntimeError(
                f"VHM0 grid {finite_counts.shape} does not match coordinate grid {lat_grid.shape}."
            )

        for iy in range(lat_grid.shape[0]):
            for ix in range(lat_grid.shape[1]):
                lat = float(lat_grid[iy, ix])
                lon = float(lon_grid[iy, ix])
                dx_km = (lon - center_lon) * 111.32 * np.cos(np.deg2rad(center_lat))
                dy_km = (lat - center_lat) * 111.32
                distance_km = float(np.hypot(dx_km, dy_km))
                count = int(finite_counts[iy, ix])
                node_rows.append({
                    "latitude": lat,
                    "longitude": lon,
                    "distance_from_AOI_center_km_approx": distance_km,
                    "VHM0_valid_hours": count,
                    "VHM0_valid_fraction": count / max(1, total_times),
                    "VHM0_median_m": float(np.nanmedian(hs[:, iy, ix])) if count else np.nan,
                    "VHM0_p95_m": float(np.nanquantile(hs[:, iy, ix], 0.95)) if count else np.nan,
                })

        for var in ("VHM0", "VTPK", "VMDR"):
            da = ds[var].load().to_masked_array(copy=True).filled(np.nan).astype(float)
            finite = np.isfinite(da)
            summaries.append({
                "variable": var,
                "units": str(ds[var].attrs.get("units", "")),
                "dimensions": ",".join(ds[var].dims),
                "array_size": int(da.size),
                "finite_count": int(finite.sum()),
                "finite_fraction": float(finite.mean()),
                "minimum": float(np.nanmin(da)) if finite.any() else np.nan,
                "median": float(np.nanmedian(da)) if finite.any() else np.nan,
                "maximum": float(np.nanmax(da)) if finite.any() else np.nan,
            })

        attrs = {str(k): str(v) for k, v in ds.attrs.items()}
        dims = {str(k): int(v) for k, v in ds.sizes.items()}

    OUT.mkdir(parents=True, exist_ok=True)
    nodes = pd.DataFrame(node_rows).sort_values("distance_from_AOI_center_km_approx")
    nodes.to_csv(OUT / "ibi_wave_grid_support.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(summaries).to_csv(
        OUT / "ibi_wave_variable_audit.csv", index=False, encoding="utf-8-sig"
    )
    report = {
        "input": str(INPUT),
        "file_bytes": INPUT.stat().st_size,
        "dimensions": dims,
        "time_coordinate": time_name,
        "time_steps": int(len(times)),
        "time_start_utc": str(times.min()),
        "time_end_utc": str(times.max()),
        "time_steps_expected_hourly": bool(
            len(times) < 2
            or np.all(np.diff(times.asi8) == 3_600_000_000_000)
        ),
        "latitude_coordinate": lat_name,
        "longitude_coordinate": lon_name,
        "AOI_center_wgs84": {"longitude": center_lon, "latitude": center_lat},
        "grid_nodes": int(len(nodes)),
        "nearest_grid_node_distance_km_approx": float(
            nodes.iloc[0]["distance_from_AOI_center_km_approx"]
        ) if len(nodes) else None,
        "VHM0_nodes_with_at_least_90_percent_valid_hours": int(
            (nodes["VHM0_valid_fraction"] >= 0.90).sum()
        ),
        "global_attributes": attrs,
        "interpretation": (
            "Regional wave forcing for event context; not surf-zone truth, a local gauge, "
            "or direct validation of beach response."
        ),
    }
    (OUT / "ibi_wave_forcing_audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Read-only IBI wave forcing audit complete; NetCDF was not changed.")
    print(f"Grid nodes: {len(nodes)}; hourly steps: {len(times)}")
    print(f"Coverage: {times.min()} to {times.max()} UTC")
    print(
        "Nearest grid node to AOI center: "
        f"{report['nearest_grid_node_distance_km_approx']:.2f} km; "
        f"nodes with >=90% valid hours: {report['VHM0_nodes_with_at_least_90_percent_valid_hours']}"
    )
    print(f"Audit outputs: {OUT}")
    print("Audit support and grid distance before using the series to label storm events.")


if __name__ == "__main__":
    main()
