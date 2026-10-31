"""SHA-256 verified runtime loader and split-conformal CQR inference engine."""
from __future__ import annotations

import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

import joblib
import numpy as np
from pydantic import BaseModel, Field

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"


class CalibratedHydrologyRequest(BaseModel):
    coastal: Literal[0, 1] = 0
    elevation_m: float = Field(ge=-50, le=8000)
    precip_1d_mm: float = Field(ge=0, le=2000)
    precip_3d_mm: float = Field(ge=0, le=4000)
    precip_7d_mm: float = Field(ge=0, le=6000)
    soil_moisture_pct: float = Field(ge=0, le=100)
    rel_humidity_pct: float = Field(ge=0, le=100)
    day_of_year: int = Field(default=200, ge=1, le=366)
    discharge_lag_mean_m3s: Optional[float] = Field(default=None, ge=0, le=1e6)
    declared_discharge_m3s: Optional[float] = Field(default=None, ge=0, le=1e6)
    target_threshold_m3s: Optional[float] = Field(default=None, gt=0, le=1e6)


class CalibratedEmissionsRequest(BaseModel):
    route: str = Field(min_length=2, max_length=32)
    capacity_tpy: float = Field(gt=0, le=1e8)
    grid_gco2_kwh: float = Field(ge=0, le=3000)
    ct_prior_ef: Optional[float] = Field(default=None, gt=0, le=50)
    declared_see_tco2_per_t: Optional[float] = Field(default=None, ge=0, le=50)


def _verify_and_load(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest_path = MODELS_DIR / f"{name}_manifest.json"
    bin_path = MODELS_DIR / f"{name}.joblib"
    if not manifest_path.is_file() or not bin_path.is_file():
        raise ValueError(f"CONFORMAL_MODEL_UNAVAILABLE: missing frozen artifact {name}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual_sha = hashlib.sha256(bin_path.read_bytes()).hexdigest()
    if actual_sha != manifest.get("artifact_sha256"):
        raise ValueError(f"CONFORMAL_MODEL_TAMPERED: sha256 mismatch for {name}")
    bundle = joblib.load(bin_path)
    return bundle, manifest


@lru_cache(maxsize=4)
def get_verified_model(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    return _verify_and_load(name)


def screen_hydrology_conformal(req: CalibratedHydrologyRequest) -> dict[str, Any]:
    """Run verified split-CQR river discharge interval prediction."""
    bundle, manifest = get_verified_model("conformal_hydrology_cqr_v1")
    doy_rad = 2.0 * math.pi * float(req.day_of_year) / 365.25
    lag_val = float(req.discharge_lag_mean_m3s) if req.discharge_lag_mean_m3s is not None else math.nan
    X = np.array([[
        float(req.coastal),
        float(req.elevation_m),
        float(req.precip_1d_mm),
        float(req.precip_3d_mm),
        float(req.precip_7d_mm),
        float(req.soil_moisture_pct),
        float(req.rel_humidity_pct),
        math.sin(doy_rad),
        math.cos(doy_rad),
        lag_val,
    ]], dtype=np.float64)

    P_raw = np.sort(np.column_stack([m.predict(X) for m in bundle["models"]]), axis=1)[0]
    regime = "with_prior" if req.discharge_lag_mean_m3s is not None else "no_prior"
    monsoon = 1 if 152 <= int(req.day_of_year) <= 273 else 0
    off_map = bundle["offsets"][regime]
    off = off_map.get(f"{int(req.coastal)}_{monsoon}") or off_map[str(int(req.coastal))]
    if "q_hat" in off:
        q_hat = float(off["q_hat"])
        lo_log = max(0.0, min(float(P_raw[0]) - q_hat, float(P_raw[1])))
        hi_log = max(float(P_raw[2]) + q_hat, float(P_raw[1]))
    else:
        lo_log = max(0.0, min(float(P_raw[0]) - float(off["lower"]), float(P_raw[1])))
        hi_log = max(float(P_raw[2]) + float(off["upper"]), float(P_raw[1]))

    q05 = round(float(math.expm1(lo_log)), 4)
    q50 = round(float(math.expm1(max(0.0, float(P_raw[1])))), 4)
    q95 = round(float(math.expm1(hi_log)), 4)
    width = round(max(0.0, q95 - q05), 4)
    ratio = round(width / max(0.001, q50), 4)

    test_metrics = manifest["test_with_prior"] if regime == "with_prior" else manifest["test_no_prior"]
    verdict = "CALIBRATED_INTERVAL_COMPUTED"
    band = "green"
    if req.declared_discharge_m3s is not None:
        d = float(req.declared_discharge_m3s)
        if d < q05 or d > q95:
            band = "red"
            verdict = "OUTSIDE_CALIBRATED_90PCT_INTERVAL"
        elif ratio > 1.5:
            band = "amber"
    elif req.target_threshold_m3s is not None:
        if q05 >= req.target_threshold_m3s:
            verdict = "EXCEEDS_THRESHOLD_WITH_90PCT_CONFIDENCE"
            band = "red"
        elif q95 >= req.target_threshold_m3s:
            verdict = "UNCERTAIN_THRESHOLD_OVERLAP"
            band = "amber"
        else:
            verdict = "BELOW_THRESHOLD_90PCT"
            band = "green"

    return {
        "model_id": manifest["model_id"],
        "method": manifest["method"],
        "is_calibrated": True,
        "confidence_level": 0.90,
        "calibration_method": "SPLIT_CQR_HGBR_V1",
        "regime": regime,
        "lower_bound_m3s": q05,
        "median_m3s": q50,
        "upper_bound_m3s": q95,
        "interval_width_m3s": width,
        "uncertainty_ratio": ratio,
        "band": band,
        "verdict": verdict,
        "measured_test_coverage": test_metrics["coverage_calibrated"],
        "raw_test_coverage": test_metrics["coverage_raw"],
        "mae_improvement_vs_baseline": test_metrics["mae_improvement_vs_baseline"],
        "model_version_hash": manifest["model_version_hash"],
        "dataset_sha256": manifest["dataset_sha256"],
    }


def screen_emissions_conformal(req: CalibratedEmissionsRequest) -> dict[str, Any]:
    """Run verified EmbedProof-parity split-CQR steel emissions intensity screening."""
    bundle, manifest = get_verified_model("conformal_emissions_cqr_v1")
    route_key = req.route.strip().upper().replace("_", "-")
    if route_key not in bundle["route_codes"]:
        raise ValueError(f"Unsupported route '{req.route}'; expected one of {sorted(bundle['route_codes'])}")
    prior = float(req.ct_prior_ef) if req.ct_prior_ef is not None else math.nan
    X = np.array([[float(bundle["route_codes"][route_key]), float(req.capacity_tpy), float(req.grid_gco2_kwh), prior]], dtype=np.float64)

    P_raw = np.sort(np.column_stack([m.predict(X) for m in bundle["models"]]), axis=1)[0]
    regime = "with_prior" if req.ct_prior_ef is not None else "no_prior"
    off = bundle["offsets"][regime][route_key]
    lo = max(0.0, min(float(P_raw[0]) - float(off["lower"]), float(P_raw[1])))
    hi = max(float(P_raw[2]) + float(off["upper"]), float(P_raw[1]))
    q05, q50, q95 = round(lo, 4), round(max(0.0, float(P_raw[1])), 4), round(hi, 4)

    score = 0
    band = "green"
    if req.declared_see_tco2_per_t is not None:
        see = float(req.declared_see_tco2_per_t)
        width = q50 - q05
        frac = (q05 - see) / width if width > 1e-12 else (1.0 if see < q05 else 0.0)
        score = int(math.floor(min(max(frac, 0.0), 1.0) * 100.0 + 0.5))
        band = "green" if score <= 30 else ("amber" if score <= 60 else "red")

    test_metrics = manifest["test_with_prior"] if regime == "with_prior" else manifest["test_no_prior"]
    return {
        "model_id": manifest["model_id"],
        "method": manifest["method"],
        "is_calibrated": True,
        "confidence_level": 0.90,
        "calibration_method": "EMBEDPROOF_SPLIT_CQR_HGBR_V1",
        "regime": regime,
        "route": route_key,
        "q05_tco2_per_t": q05,
        "q50_tco2_per_t": q50,
        "q95_tco2_per_t": q95,
        "risk_score": score,
        "band": band,
        "measured_test_coverage": test_metrics["coverage_calibrated"],
        "raw_test_coverage": test_metrics["coverage_raw"],
        "mae_improvement_vs_baseline": test_metrics["mae_improvement_vs_baseline"],
        "model_version_hash": manifest["model_version_hash"],
        "dataset_sha256": manifest["dataset_sha256"],
    }
