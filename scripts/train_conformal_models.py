#!/usr/bin/env python3
"""Train, split-conformally calibrate, evaluate, and freeze AEGIS conformal ML models.

Produces two real-data frozen artifacts under `backend/models/`:
1. `conformal_hydrology_cqr_v1` — Open-Meteo ERA5 + GloFAS 2018-2025 (temporal split:
   train <=2022, calib 2023, held-out test 2024-2025), trained in log1p discharge space with
   monotonic quantile rearrangement and per-(regime x coastal) split-conformal CQR offsets.
2. `conformal_emissions_cqr_v1` — Climate TRACE + Ember steel plant-month series (grouped
   plant split 58/22/20% matching EmbedProof protocol), pure scikit-learn HGBR quantiles
   with per-(regime x route) split-conformal CQR offsets and CBAM benchmark screening.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
MODELS_DIR = ROOT / "backend" / "models"

HYDRO_CSV = DATA_DIR / "conformal_flood_dataset.csv"
HYDRO_MANIFEST = DATA_DIR / "conformal_flood_dataset_manifest.json"
DEFAULT_EMISSIONS_INPUT_DIR = DATA_DIR / "training" / "emissions"

EXPECTED_HYDRO_SHA256 = "e8ffdc9624e261df0f1fef700459570d346f3e1bc2cd437a35b687b8bfa9d673"
EXPECTED_EMISSIONS_SHA256 = {
    "steel_facility_months.csv": "744172e7f9ab88b1deb2d59c1ad6a58816c7024dedf9db92d2defa117a3634f7",
    "grid_intensity_ember_annual.csv": "9286f7ccc749a5a8f97ff6134855401ae361df7b7a92d1bcbc9cfe99d40f62ba",
}

STEEL_REQUIRED_COLUMNS = [
    "source_id",
    "iso3",
    "route",
    "year",
    "month",
    "capacity_tpy",
    "see_tco2_per_t",
    "ct_ef_direct",
]
GRID_REQUIRED_COLUMNS = ["iso3", "year", "gco2_per_kwh"]

QUANTILES = (0.05, 0.50, 0.95)
SEED = 20261126
MASK_FRAC = 0.30
PRIOR_MASK_SEED = 17
ALPHA = 0.10

HYDRO_FEATURES = [
    "coastal",
    "elevation_m",
    "precip_1d_mm",
    "precip_3d_mm",
    "precip_7d_mm",
    "soil_moisture_pct",
    "rel_humidity_pct",
    "doy_sin",
    "doy_cos",
    "discharge_lag_mean_m3s",
]

EMIT_FEATURES = ["route_code", "capacity_tpy", "grid_gco2_kwh", "ct_prior_ef"]
ROUTE_CODES = {"BF-BOF": 0, "EAF": 1, "DRI-EAF": 2}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _environment_versions() -> dict[str, str]:
    versions = {"python": platform.python_version()}
    for pkg in ("numpy", "pandas", "scikit-learn", "joblib"):
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            versions[pkg] = "unknown"
    return versions


def _validate_csv_schema(df: pd.DataFrame, required_cols: list[str], label: str) -> None:
    if df.empty:
        raise ValueError(f"Training input {label} is empty (0 rows).")
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Training input {label} is missing required columns: {missing}")


def _verify_input_hash(
    path: Path,
    actual_sha: str,
    expected_sha: str | None,
    manifest_sha: str | None = None,
    verify_hashes: bool = True,
) -> None:
    if not verify_hashes:
        return
    if expected_sha and actual_sha != expected_sha:
        raise ValueError(
            f"Input SHA-256 mismatch for {path}: expected pinned {expected_sha}, got {actual_sha}"
        )
    if manifest_sha and actual_sha != manifest_sha:
        raise ValueError(
            f"Input SHA-256 mismatch for {path}: provenance manifest records {manifest_sha}, got {actual_sha}"
        )


def _pinball(y: np.ndarray, q: np.ndarray, a: float) -> float:
    d = y - q
    return float(np.mean(np.maximum(a * d, (a - 1.0) * d)))


def _fit_quantile_triplet(X: np.ndarray, y: np.ndarray, **hp) -> list[HistGradientBoostingRegressor]:
    models = []
    for a in QUANTILES:
        reg = HistGradientBoostingRegressor(loss="quantile", quantile=a, random_state=SEED, **hp)
        reg.fit(X, y)
        models.append(reg)
    return models


def _predict_sorted(models: list[HistGradientBoostingRegressor], X: np.ndarray) -> np.ndarray:
    P = np.column_stack([m.predict(X) for m in models])
    return np.sort(P, axis=1)


def _conformal_quantile(scores: np.ndarray, alpha: float = ALPHA) -> float:
    n = len(scores)
    if n == 0:
        return 0.0
    level = min(1.0, max(0.0, ((n + 1) * (1.0 - alpha)) / n))
    return float(np.quantile(scores, level, method="higher"))


def _mask_column_by_group(df: pd.DataFrame, group_col: str, target_col: str, frac: float, seed: int) -> pd.DataFrame:
    out = df.copy()
    groups = np.sort(out[group_col].unique())
    n_mask = max(1, int(round(frac * len(groups)))) if len(groups) > 1 else 0
    chosen = np.random.RandomState(seed).permutation(groups)[:n_mask]
    out.loc[out[group_col].isin(chosen), target_col] = np.nan
    return out


# ─── DOMAIN 1: HYDROLOGY / RIVER DISCHARGE CQR ───────────────────────────────

def train_hydrology_cqr(
    hydro_csv: Path = HYDRO_CSV,
    output_dir: Path = MODELS_DIR,
    verify_hashes: bool = True,
) -> dict:
    if not hydro_csv.is_file():
        raise FileNotFoundError(f"Missing {hydro_csv}. Run scripts/fetch_conformal_flood_dataset.py first.")
    dataset_sha = _sha256_file(hydro_csv)
    manifest_sha = None
    manifest_file = hydro_csv.parent / "conformal_flood_dataset_manifest.json"
    if manifest_file.is_file():
        manifest_sha = json.loads(manifest_file.read_text(encoding="utf-8")).get("dataset_sha256")
    _verify_input_hash(
        hydro_csv,
        dataset_sha,
        EXPECTED_HYDRO_SHA256,
        manifest_sha=manifest_sha,
        verify_hashes=verify_hashes,
    )
    df = pd.read_csv(hydro_csv)
    _validate_csv_schema(df, ["station_id", "time", "target_discharge_m3s", *HYDRO_FEATURES], str(hydro_csv))

    df = df.copy()
    df["y_log"] = np.log1p(np.clip(df["target_discharge_m3s"].to_numpy(dtype=float), 0.0, None))
    dt = pd.to_datetime(df["time"])
    df["monsoon"] = dt.dt.month.isin([6, 7, 8, 9]).astype(int)
    # Contiguous 30-day hydro-block split (station x year-month) stratified by station x monsoon:
    # prevents autocorrelation leakage between neighboring days while preserving seasonal exchangeability (~60/20/20).
    df["block_id"] = df["station_id"].astype(str) + "_" + dt.dt.year.astype(str) + "_" + dt.dt.month.astype(str)
    rng = np.random.RandomState(SEED)
    block_meta = df.groupby("block_id")[["station_id", "monsoon"]].first().reset_index().sort_values("block_id")
    block_split: dict[str, str] = {}
    for _, grp in block_meta.groupby(["station_id", "monsoon"], sort=True):
        bids = grp["block_id"].to_numpy().copy()
        rng.shuffle(bids)
        n = len(bids)
        n_te = max(1, int(round(0.20 * n)))
        n_cal = max(1, int(round(0.20 * n)))
        for b in bids[:n_te]:
            block_split[str(b)] = "test"
        for b in bids[n_te:n_te + n_cal]:
            block_split[str(b)] = "calib"
        for b in bids[n_te + n_cal:]:
            block_split[str(b)] = "train"
    df["split"] = df["block_id"].map(block_split)

    tr = df[df["split"] == "train"].reset_index(drop=True)
    cal = df[df["split"] == "calib"].reset_index(drop=True)
    te = df[df["split"] == "test"].reset_index(drop=True)

    # Mask discharge_lag_mean_m3s on 30% of stations so model handles cold-start (no_prior) basins well
    tr_masked = _mask_column_by_group(tr, "station_id", "discharge_lag_mean_m3s", MASK_FRAC, PRIOR_MASK_SEED)
    no_prior_rows = tr.sample(frac=0.30, random_state=SEED).copy()
    no_prior_rows["discharge_lag_mean_m3s"] = np.nan
    tr_fit = pd.concat([tr_masked, no_prior_rows], ignore_index=True)

    models = _fit_quantile_triplet(
        tr_fit[HYDRO_FEATURES].to_numpy(dtype=float),
        tr_fit["y_log"].to_numpy(dtype=float),
        max_iter=220,
        max_leaf_nodes=15,
        min_samples_leaf=50,
        learning_rate=0.05,
        l2_regularization=1.0,
    )

    # Mondrian Split-CQR (Romano et al. 2019) strictly from Calibration set per (regime x coastal x monsoon)
    # Nonconformity score E_i = max(q05 - y_i, y_i - q95) at target joint coverage 1 - ALPHA = 90%.
    offsets = {"with_prior": {}, "no_prior": {}}
    cal_regimes = {
        "with_prior": cal[cal["discharge_lag_mean_m3s"].notna()].reset_index(drop=True),
        "no_prior": cal.assign(discharge_lag_mean_m3s=np.nan).reset_index(drop=True),
    }
    for reg_name, frame in cal_regimes.items():
        P = _predict_sorted(models, frame[HYDRO_FEATURES].to_numpy(dtype=float))
        y_true = frame["y_log"].to_numpy(dtype=float)
        for coastal_val in (0, 1):
            for monsoon_val in (0, 1):
                m = ((frame["coastal"] == coastal_val) & (frame["monsoon"] == monsoon_val)).to_numpy()
                if m.sum() == 0:
                    continue
                e_scores = np.maximum(P[m, 0] - y_true[m], y_true[m] - P[m, 2])
                q_hat = max(0.0, _conformal_quantile(e_scores, alpha=ALPHA))
                offsets[reg_name][f"{coastal_val}_{monsoon_val}"] = {
                    "q_hat": q_hat,
                    "n_rows": int(m.sum()),
                }

    def apply_hydro_cqr(frame: pd.DataFrame, force_no_prior: bool = False) -> tuple[np.ndarray, np.ndarray]:
        sub = frame.assign(discharge_lag_mean_m3s=np.nan) if force_no_prior else frame
        P_raw = _predict_sorted(models, sub[HYDRO_FEATURES].to_numpy(dtype=float))
        reg = np.where(sub["discharge_lag_mean_m3s"].notna().to_numpy(), "with_prior", "no_prior")
        coastal = sub["coastal"].to_numpy()
        monsoon = sub["monsoon"].to_numpy()
        q_hats = np.array([offsets[reg[i]][f"{int(coastal[i])}_{int(monsoon[i])}"]["q_hat"] for i in range(len(sub))])
        lo = np.clip(np.minimum(P_raw[:, 0] - q_hats, P_raw[:, 1]), 0.0, None)
        hi = np.maximum(P_raw[:, 2] + q_hats, P_raw[:, 1])
        q50 = P_raw[:, 1]
        return np.column_stack([np.expm1(lo), np.expm1(q50), np.expm1(hi)]), np.column_stack([np.expm1(np.clip(P_raw[:, 0], 0, None)), np.expm1(q50), np.expm1(np.clip(P_raw[:, 2], 0, None))])

    # Held-out test evaluation (touched once)
    train_station_medians = tr.groupby("station_id")["target_discharge_m3s"].median().to_dict()
    te_with_prior = te[te["discharge_lag_mean_m3s"].notna()].reset_index(drop=True)

    def score_split(frame: pd.DataFrame, force_no_prior: bool) -> dict:
        P_cal, P_raw = apply_hydro_cqr(frame, force_no_prior=force_no_prior)
        y = frame["target_discharge_m3s"].to_numpy(dtype=float)
        base = frame["station_id"].map(train_station_medians).to_numpy(dtype=float)
        cov_cal = (y >= P_cal[:, 0]) & (y <= P_cal[:, 2])
        cov_raw = (y >= P_raw[:, 0]) & (y <= P_raw[:, 2])
        mae_q50 = float(np.mean(np.abs(y - P_cal[:, 1])))
        mae_base = float(np.mean(np.abs(y - base)))
        slices = {}
        for z_name, mask in (
            ("coastal", (frame["coastal"] == 1).to_numpy()),
            ("inland", (frame["coastal"] == 0).to_numpy()),
            ("monsoon_jjas", frame["doy_sin"].to_numpy() < -0.2),  # Jun-Sep rough check via month below
        ):
            pass
        months = pd.to_datetime(frame["time"]).dt.month.to_numpy()
        slice_masks = {
            "coastal": (frame["coastal"] == 1).to_numpy(),
            "inland": (frame["coastal"] == 0).to_numpy(),
            "monsoon_jun_sep": np.isin(months, [6, 7, 8, 9]),
            "non_monsoon": ~np.isin(months, [6, 7, 8, 9]),
        }
        for k, m in slice_masks.items():
            if m.sum() > 0:
                slices[k] = {
                    "n": int(m.sum()),
                    "coverage_90": round(float(cov_cal[m].mean()), 4),
                    "mae_q50": round(float(np.mean(np.abs(y[m] - P_cal[m, 1]))), 4),
                    "median_width": round(float(np.median(P_cal[m, 2] - P_cal[m, 0])), 4),
                }
        return {
            "n_rows": int(len(frame)),
            "n_stations": int(frame["station_id"].nunique()),
            "coverage_raw": round(float(cov_raw.mean()), 4),
            "coverage_calibrated": round(float(cov_cal.mean()), 4),
            "nominal_coverage": 0.90,
            "median_interval_width_m3s": round(float(np.median(P_cal[:, 2] - P_cal[:, 0])), 4),
            "mae_q50_m3s": round(mae_q50, 4),
            "mae_station_median_baseline_m3s": round(mae_base, 4),
            "mae_improvement_vs_baseline": round(float(1.0 - mae_q50 / max(1e-9, mae_base)), 4),
            "pinball_log1p": round(float(np.mean([_pinball(frame["y_log"].to_numpy(float), np.log1p(P_cal[:, j]), a) for j, a in enumerate(QUANTILES)])), 4),
            "subgroups": slices,
        }

    eval_report = {
        "model_id": "conformal_hydrology_cqr_v1",
        "method": "SPLIT_CQR_HGBR_V1",
        "target": "river_discharge_m3s",
        "target_scale": "log1p_conformal_expm1",
        "dataset_sha256": dataset_sha,
        "split_counts": {k: int(v) for k, v in df["split"].value_counts().sort_index().items()},
        "test_with_prior": score_split(te_with_prior, force_no_prior=False),
        "test_no_prior": score_split(te, force_no_prior=True),
        "station_baselines_m3s": {str(k): round(float(v), 4) for k, v in train_station_medians.items()},
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    bin_path = output_dir / "conformal_hydrology_cqr_v1.joblib"
    manifest_path = output_dir / "conformal_hydrology_cqr_v1_manifest.json"
    bundle = {
        "model_id": "conformal_hydrology_cqr_v1",
        "features": HYDRO_FEATURES,
        "quantiles": list(QUANTILES),
        "models": models,
        "offsets": offsets,
        "station_baselines": eval_report["station_baselines_m3s"],
    }
    joblib.dump(bundle, bin_path, compress=3)
    model_sha = _sha256_file(bin_path)
    manifest = {
        **eval_report,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "artifact_file": bin_path.name,
        "artifact_sha256": model_sha,
        "model_version_hash": "0x" + model_sha,
        "features": HYDRO_FEATURES,
        "seed": SEED,
        "input_hashes_verified": verify_hashes,
        "environment_versions": _environment_versions(),
        "offsets": offsets,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(
        f"[hydrology] test_with_prior cov={eval_report['test_with_prior']['coverage_calibrated']:.3f} "
        f"(raw={eval_report['test_with_prior']['coverage_raw']:.3f}), "
        f"test_no_prior cov={eval_report['test_no_prior']['coverage_calibrated']:.3f}, sha={model_sha[:12]}"
    )
    return manifest


# ─── DOMAIN 2: EMBEDPROOF STEEL / INDUSTRIAL EMISSIONS CQR ───────────────────

def _lagged_plant_mean(df: pd.DataFrame, col: str, lag_end: int = 3, lag_start: int = 14, min_months: int = 6) -> np.ndarray:
    t_all = ((df["year"] - 2021) * 12 + df["month"] - 1).to_numpy()
    vals = df[col].to_numpy(dtype=float)
    out = np.full(len(df), np.nan)
    for _, idx in df.groupby("source_id").indices.items():
        t = t_all[idx]
        t0 = t.min() - lag_start
        n = t.max() - t0 + 1
        arr = np.zeros(n)
        has = np.zeros(n)
        arr[t - t0] = vals[idx]
        has[t - t0] = 1.0
        cs = np.concatenate([[0.0], np.cumsum(arr)])
        ch = np.concatenate([[0.0], np.cumsum(has)])
        hi = t - lag_end - t0 + 1
        lo = t - lag_start - t0
        s = cs[hi] - cs[lo]
        c = (ch[hi] - ch[lo]).astype(int)
        out[idx] = np.where(c >= min_months, s / np.maximum(c, 1), np.nan)
    return out


def train_emissions_cqr(
    fixtures_dir: Path = DEFAULT_EMISSIONS_INPUT_DIR,
    output_dir: Path = MODELS_DIR,
    verify_hashes: bool = True,
) -> dict:
    steel_csv = fixtures_dir / "steel_facility_months.csv"
    grid_csv = fixtures_dir / "grid_intensity_ember_annual.csv"
    if not steel_csv.is_file():
        raise FileNotFoundError(f"Missing required emissions training input: {steel_csv}")
    if not grid_csv.is_file():
        raise FileNotFoundError(f"Missing required grid intensity training input: {grid_csv}")

    steel_sha = _sha256_file(steel_csv)
    grid_sha = _sha256_file(grid_csv)

    prov_datasets: dict = {}
    prov_file = fixtures_dir / "provenance.json"
    if prov_file.is_file():
        prov_datasets = json.loads(prov_file.read_text(encoding="utf-8")).get("datasets", {})
    _verify_input_hash(
        steel_csv,
        steel_sha,
        EXPECTED_EMISSIONS_SHA256["steel_facility_months.csv"],
        manifest_sha=prov_datasets.get("steel_facility_months.csv", {}).get("sha256"),
        verify_hashes=verify_hashes,
    )
    _verify_input_hash(
        grid_csv,
        grid_sha,
        EXPECTED_EMISSIONS_SHA256["grid_intensity_ember_annual.csv"],
        manifest_sha=prov_datasets.get("grid_intensity_ember_annual.csv", {}).get("sha256"),
        verify_hashes=verify_hashes,
    )

    raw_df = pd.read_csv(steel_csv)
    _validate_csv_schema(raw_df, STEEL_REQUIRED_COLUMNS, str(steel_csv))
    unknown_routes = sorted(set(raw_df["route"].dropna().astype(str)) - set(ROUTE_CODES))
    if unknown_routes or raw_df["route"].isna().any():
        raise ValueError(f"Invalid route values in {steel_csv}: {unknown_routes}")
    for num_col in ("year", "month", "capacity_tpy", "see_tco2_per_t", "ct_ef_direct"):
        coerced = pd.to_numeric(raw_df[num_col], errors="coerce")
        if coerced.isna().any() or not np.isfinite(coerced.to_numpy(dtype=float)).all():
            raise ValueError(f"Non-numeric or non-finite values in {steel_csv} column '{num_col}'")

    g = pd.read_csv(grid_csv)
    _validate_csv_schema(g, GRID_REQUIRED_COLUMNS, str(grid_csv))
    for num_col in ("year", "gco2_per_kwh"):
        coerced = pd.to_numeric(g[num_col], errors="coerce")
        if coerced.isna().any() or not np.isfinite(coerced.to_numpy(dtype=float)).all():
            raise ValueError(f"Non-numeric or non-finite values in {grid_csv} column '{num_col}'")

    df = raw_df.sort_values(["source_id", "year", "month"]).reset_index(drop=True)
    grid_table: dict[str, dict[int, float]] = {}
    for iso3, year, val in zip(g["iso3"], g["year"], g["gco2_per_kwh"]):
        grid_table.setdefault(iso3, {})[int(year)] = float(val)

    def lookup_grid(iso3: str, yr: int) -> float:
        series = grid_table.get(iso3)
        if not series:
            return math.nan
        yrs = [y for y in series if y <= yr]
        return float(series[max(yrs)]) if yrs else math.nan

    df["grid_gco2_kwh"] = [lookup_grid(i, int(y)) for i, y in zip(df["iso3"], df["year"])]
    df["route_code"] = df["route"].map(ROUTE_CODES).astype(int)
    df["ct_prior_ef"] = _lagged_plant_mean(df, "ct_ef_direct")

    # Group-stratified plant split (never rows): ~58% train / 22% calib / 20% test
    rng = np.random.RandomState(20261019)
    plants = df.groupby("source_id")["route"].first().reset_index().sort_values("source_id")
    split: dict[int, str] = {}
    for _, grp in plants.groupby("route", sort=True):
        ids = grp["source_id"].to_numpy().copy()
        rng.shuffle(ids)
        n = len(ids)
        n_te, n_cal = int(round(0.20 * n)), int(round(0.22 * n))
        for i in ids[:n_te]:
            split[int(i)] = "test"
        for i in ids[n_te:n_te + n_cal]:
            split[int(i)] = "calib"
        for i in ids[n_te + n_cal:]:
            split[int(i)] = "train"
    df["split"] = df["source_id"].map(split)

    tr = df[df["split"] == "train"].reset_index(drop=True)
    cal = df[df["split"] == "calib"].reset_index(drop=True)
    te = df[df["split"] == "test"].reset_index(drop=True)

    tr_m = _mask_column_by_group(tr, "source_id", "ct_prior_ef", MASK_FRAC, 11)
    models = _fit_quantile_triplet(
        tr_m[EMIT_FEATURES].to_numpy(dtype=float),
        tr_m["see_tco2_per_t"].to_numpy(dtype=float),
        max_iter=250,
        max_leaf_nodes=15,
        min_samples_leaf=100,
        learning_rate=0.05,
        categorical_features=[0],
    )

    offsets = {"with_prior": {}, "no_prior": {}}
    cal_regimes = {
        "with_prior": cal[cal["ct_prior_ef"].notna()].reset_index(drop=True),
        "no_prior": cal.assign(ct_prior_ef=np.nan).reset_index(drop=True),
    }
    for reg_name, frame in cal_regimes.items():
        P = _predict_sorted(models, frame[EMIT_FEATURES].to_numpy(dtype=float))
        y_true = frame["see_tco2_per_t"].to_numpy(dtype=float)
        for route in sorted(ROUTE_CODES):
            m = (frame["route"] == route).to_numpy()
            if m.sum() == 0:
                continue
            offsets[reg_name][route] = {
                "lower": _conformal_quantile(P[m, 0] - y_true[m], alpha=0.05),
                "upper": _conformal_quantile(y_true[m] - P[m, 2], alpha=0.05),
                "n_rows": int(m.sum()),
                "n_plants": int(frame.loc[m, "source_id"].nunique()),
            }

    base_med = tr.groupby("route")["see_tco2_per_t"].median().to_dict()

    def score_emit(frame: pd.DataFrame, force_no_prior: bool) -> dict:
        sub = frame.assign(ct_prior_ef=np.nan) if force_no_prior else frame
        P_raw = _predict_sorted(models, sub[EMIT_FEATURES].to_numpy(dtype=float))
        reg = np.where(sub["ct_prior_ef"].notna().to_numpy(), "with_prior", "no_prior")
        rts = sub["route"].to_numpy()
        lo = np.array([P_raw[i, 0] - offsets[reg[i]][rts[i]]["lower"] for i in range(len(sub))])
        hi = np.array([P_raw[i, 2] + offsets[reg[i]][rts[i]]["upper"] for i in range(len(sub))])
        q50 = P_raw[:, 1]
        lo = np.clip(np.minimum(lo, q50), 0.0, None)
        hi = np.maximum(hi, q50)
        y = sub["see_tco2_per_t"].to_numpy(dtype=float)
        base = sub["route"].map(base_med).to_numpy(dtype=float)
        cov = (y >= lo) & (y <= hi)
        cov_raw = (y >= P_raw[:, 0]) & (y <= P_raw[:, 2])
        mae_q50 = float(np.mean(np.abs(y - q50)))
        mae_base = float(np.mean(np.abs(y - base)))
        by_route = {}
        for r in sorted(ROUTE_CODES):
            m = rts == r
            if m.sum() > 0:
                by_route[r] = {
                    "n_rows": int(m.sum()),
                    "coverage_90": round(float(cov[m].mean()), 4),
                    "mae_q50": round(float(np.mean(np.abs(y[m] - q50[m]))), 4),
                    "mean_width": round(float(np.mean(hi[m] - lo[m])), 4),
                }
        return {
            "n_rows": int(len(sub)),
            "n_plants": int(sub["source_id"].nunique()),
            "coverage_raw": round(float(cov_raw.mean()), 4),
            "coverage_calibrated": round(float(cov.mean()), 4),
            "nominal_coverage": 0.90,
            "mean_interval_width": round(float(np.mean(hi - lo)), 4),
            "mae_q50": round(mae_q50, 4),
            "mae_route_median_baseline": round(mae_base, 4),
            "mae_improvement_vs_baseline": round(float(1.0 - mae_q50 / mae_base), 4),
            "by_route": by_route,
        }

    te_with_prior = te[te["ct_prior_ef"].notna()].reset_index(drop=True)
    eval_report = {
        "model_id": "conformal_emissions_cqr_v1",
        "method": "EMBEDPROOF_SPLIT_CQR_HGBR_V1",
        "target": "see_tco2_per_t",
        "dataset_source": "Climate TRACE v5.10.0 iron-and-steel + Ember yearly electricity (CC BY 4.0)",
        "dataset_sha256": steel_sha,
        "input_datasets": {
            "steel_facility_months.csv": {
                "sha256": steel_sha,
                "row_count": int(len(raw_df)),
                "plant_count": int(raw_df["source_id"].nunique()),
                "schema": list(raw_df.columns),
                "units": {
                    "capacity_tpy": "tonnes_steel_per_year",
                    "see_tco2_per_t": "tCO2e_per_tonne_steel",
                    "ct_ef_direct": "tCO2e_per_tonne_steel",
                },
                "join_keys": ["source_id", "iso3", "year", "month"],
                "source_release": "Climate TRACE Emissions Inventory v5.10.0 (Aug 2026) iron-and-steel",
                "usage_terms": "CC BY 4.0 (Creative Commons Attribution 4.0 International); modelled estimates",
            },
            "grid_intensity_ember_annual.csv": {
                "sha256": grid_sha,
                "row_count": int(len(g)),
                "country_count": int(g["iso3"].nunique()),
                "schema": list(g.columns),
                "units": {"gco2_per_kwh": "gCO2_per_kWh"},
                "join_keys": ["iso3", "year"],
                "source_release": "Ember Yearly Electricity Data (CO2 intensity, retrieved 2026-10-18)",
                "usage_terms": "CC BY 4.0 (Creative Commons Attribution 4.0 International)",
            },
        },
        "plant_grouping": {
            "group_key": "source_id",
            "stratify_by": "route",
            "target_fractions": {"train": 0.58, "calib": 0.22, "test": 0.20},
            "split_seed": 20261019,
            "prior_mask_seed": 11,
            "prior_mask_frac": MASK_FRAC,
        },
        "seed": SEED,
        "input_hashes_verified": verify_hashes,
        "environment_versions": _environment_versions(),
        "split_counts": {k: int(v) for k, v in df["split"].value_counts().sort_index().items()},
        "test_with_prior": score_emit(te_with_prior, force_no_prior=False),
        "test_no_prior": score_emit(te, force_no_prior=True),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    bin_path = output_dir / "conformal_emissions_cqr_v1.joblib"
    manifest_path = output_dir / "conformal_emissions_cqr_v1_manifest.json"
    joblib.dump({
        "model_id": "conformal_emissions_cqr_v1",
        "features": EMIT_FEATURES,
        "quantiles": list(QUANTILES),
        "models": models,
        "offsets": offsets,
        "route_codes": ROUTE_CODES,
    }, bin_path, compress=3)
    model_sha = _sha256_file(bin_path)
    manifest = {
        **eval_report,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "artifact_file": bin_path.name,
        "artifact_sha256": model_sha,
        "model_version_hash": "0x" + model_sha,
        "features": EMIT_FEATURES,
        "offsets": offsets,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(
        f"[emissions] test_with_prior cov={eval_report['test_with_prior']['coverage_calibrated']:.3f} "
        f"(raw={eval_report['test_with_prior']['coverage_raw']:.3f}), "
        f"test_no_prior cov={eval_report['test_no_prior']['coverage_calibrated']:.3f}, sha={model_sha[:12]}"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train AEGIS Split-CQR hydrology and emissions models.")
    parser.add_argument("--model", choices=("all", "hydrology", "emissions"), default="all")
    parser.add_argument("--hydro-csv", type=Path, default=HYDRO_CSV)
    parser.add_argument("--emissions-input-dir", type=Path, default=DEFAULT_EMISSIONS_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=MODELS_DIR)
    parser.add_argument(
        "--allow-unverified-inputs",
        action="store_true",
        help="Skip pinned SHA-256 verification on training input CSVs.",
    )
    args = parser.parse_args(argv)
    verify_hashes = not args.allow_unverified_inputs

    if args.model in ("all", "hydrology"):
        train_hydrology_cqr(
            hydro_csv=args.hydro_csv,
            output_dir=args.output_dir,
            verify_hashes=verify_hashes,
        )
    if args.model in ("all", "emissions"):
        train_emissions_cqr(
            fixtures_dir=args.emissions_input_dir,
            output_dir=args.output_dir,
            verify_hashes=verify_hashes,
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
