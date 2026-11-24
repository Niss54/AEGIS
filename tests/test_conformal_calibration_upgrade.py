"""Tests for Track 3 (EmbedProof++): frozen Split-CQR models, SHA-256 verification, empirical coverage, and API wiring."""
import json
from pathlib import Path
import pytest

from backend.app.conformal_calibrator import (
    CalibratedEmissionsRequest,
    CalibratedHydrologyRequest,
    screen_emissions_conformal,
    screen_hydrology_conformal,
)
from backend.app.evidence_bundle import EmbedProofEngine
from tests.test_remediation import client, water

MODELS_DIR = Path(__file__).resolve().parents[1] / "backend" / "models"


def test_frozen_conformal_manifests_verify_coverage_and_baseline_gains():
    hydro_m = json.loads((MODELS_DIR / "conformal_hydrology_cqr_v1_manifest.json").read_text(encoding="utf-8"))
    emit_m = json.loads((MODELS_DIR / "conformal_emissions_cqr_v1_manifest.json").read_text(encoding="utf-8"))

    # Empirical test-split coverage near nominal 90% and beats raw uncalibrated intervals or baseline MAE
    assert 0.85 <= hydro_m["test_with_prior"]["coverage_calibrated"] <= 0.95
    assert 0.85 <= hydro_m["test_no_prior"]["coverage_calibrated"] <= 0.95
    assert hydro_m["test_with_prior"]["mae_improvement_vs_baseline"] >= 0.40

    assert 0.85 <= emit_m["test_with_prior"]["coverage_calibrated"] <= 0.95
    assert 0.85 <= emit_m["test_no_prior"]["coverage_calibrated"] <= 0.95
    assert emit_m["test_with_prior"]["mae_improvement_vs_baseline"] >= 0.50


def test_calibrated_hydrology_and_emissions_screening():
    h = screen_hydrology_conformal(
        CalibratedHydrologyRequest(
            coastal=1,
            elevation_m=8.0,
            precip_1d_mm=95.0,
            precip_3d_mm=180.0,
            precip_7d_mm=310.0,
            soil_moisture_pct=46.0,
            rel_humidity_pct=93.0,
            day_of_year=205,
            discharge_lag_mean_m3s=3.5,
            target_threshold_m3s=50.0,
        )
    )
    assert h["is_calibrated"] is True
    assert h["confidence_level"] == 0.90
    assert h["calibration_method"] == "SPLIT_CQR_HGBR_V1"
    assert h["lower_bound_m3s"] <= h["median_m3s"] <= h["upper_bound_m3s"]
    assert h["model_version_hash"].startswith("0x")

    e = screen_emissions_conformal(
        CalibratedEmissionsRequest(
            route="EAF",
            capacity_tpy=700000,
            grid_gco2_kwh=450,
            ct_prior_ef=0.45,
            declared_see_tco2_per_t=0.05,
        )
    )
    assert e["is_calibrated"] is True
    assert e["band"] in ("amber", "red")
    assert e["q05_tco2_per_t"] <= e["q50_tco2_per_t"] <= e["q95_tco2_per_t"]


def test_raw_sample_screening_still_refuses_fake_calibration():
    with pytest.raises(ValueError, match="CALIBRATION_UNAVAILABLE"):
        EmbedProofEngine.screen_uncertainty("raw", [1.0, 2.0, 3.0], 1.5, compute_calibrated_interval=True)


def test_conformal_api_and_workflow_integration(client):
    models_resp = client.get("/integrated/conformal/models")
    assert models_resp.status_code == 200
    assert models_resp.json()["count"] == 2

    exec_resp = client.post(
        "/integrated/workflow/execute",
        json={
            "asset_id": "tank",
            "water_report": water(),
            "conformal_hydrology": {
                "coastal": 1,
                "elevation_m": 8.0,
                "precip_1d_mm": 65.0,
                "precip_3d_mm": 110.0,
                "precip_7d_mm": 210.0,
                "soil_moisture_pct": 41.0,
                "rel_humidity_pct": 89.0,
                "day_of_year": 200,
                "discharge_lag_mean_m3s": 2.4,
            },
        },
    )
    assert exec_resp.status_code == 200, exec_resp.text
    screening = exec_resp.json()["bundle"]["screening"]
    assert screening["calibrated_interval"]["is_calibrated"] is True
    assert screening["calibrated_interval"]["calibration_method"] == "SPLIT_CQR_HGBR_V1"
    assert screening["calibrated_interval"]["model_version_hash"].startswith("0x")


def test_trainer_rejects_missing_and_tampered_inputs(tmp_path):
    import shutil
    from scripts.train_conformal_models import train_emissions_cqr, train_hydrology_cqr

    repo_root = Path(__file__).resolve().parents[1]
    emit_src = repo_root / "data" / "training" / "emissions"
    hydro_src = repo_root / "data" / "conformal_flood_dataset.csv"
    out_dir = tmp_path / "models_out"

    # 1. Missing steel CSV fails
    d1 = tmp_path / "missing_steel"
    d1.mkdir()
    shutil.copy2(emit_src / "grid_intensity_ember_annual.csv", d1 / "grid_intensity_ember_annual.csv")
    with pytest.raises(FileNotFoundError, match="steel_facility_months.csv"):
        train_emissions_cqr(fixtures_dir=d1, output_dir=out_dir)

    # 2. Missing grid CSV fails
    d2 = tmp_path / "missing_grid"
    d2.mkdir()
    shutil.copy2(emit_src / "steel_facility_months.csv", d2 / "steel_facility_months.csv")
    with pytest.raises(FileNotFoundError, match="grid_intensity_ember_annual.csv"):
        train_emissions_cqr(fixtures_dir=d2, output_dir=out_dir)

    # 3. Schema-preserving numeric mutation in grid CSV fails SHA-256 verification
    d3 = tmp_path / "tampered_grid"
    d3.mkdir()
    shutil.copy2(emit_src / "steel_facility_months.csv", d3 / "steel_facility_months.csv")
    grid_lines = (emit_src / "grid_intensity_ember_annual.csv").read_text(encoding="utf-8").splitlines()
    parts = grid_lines[1].split(",")
    parts[-1] = str(float(parts[-1]) + 1.0)
    grid_lines[1] = ",".join(parts)
    (d3 / "grid_intensity_ember_annual.csv").write_text("\n".join(grid_lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Input SHA-256 mismatch"):
        train_emissions_cqr(fixtures_dir=d3, output_dir=out_dir)

    # 4. Schema-preserving numeric mutation in steel CSV fails SHA-256 verification
    d4 = tmp_path / "tampered_steel"
    d4.mkdir()
    shutil.copy2(emit_src / "grid_intensity_ember_annual.csv", d4 / "grid_intensity_ember_annual.csv")
    steel_lines = (emit_src / "steel_facility_months.csv").read_text(encoding="utf-8").splitlines()
    s_parts = steel_lines[1].split(",")
    s_parts[6] = str(float(s_parts[6]) + 0.01)
    steel_lines[1] = ",".join(s_parts)
    (d4 / "steel_facility_months.csv").write_text("\n".join(steel_lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Input SHA-256 mismatch"):
        train_emissions_cqr(fixtures_dir=d4, output_dir=out_dir)

    # 5. Schema-preserving numeric mutation in hydrology CSV fails SHA-256 verification
    d5 = tmp_path / "tampered_hydro"
    d5.mkdir()
    hydro_lines = hydro_src.read_text(encoding="utf-8").splitlines()
    h_parts = hydro_lines[1].split(",")
    h_parts[-1] = str(float(h_parts[-1]) + 0.5)
    hydro_lines[1] = ",".join(h_parts)
    tampered_hydro = d5 / "conformal_flood_dataset.csv"
    tampered_hydro.write_text("\n".join(hydro_lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Input SHA-256 mismatch"):
        train_hydrology_cqr(hydro_csv=tampered_hydro, output_dir=out_dir)
