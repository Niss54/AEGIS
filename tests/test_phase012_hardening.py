import json
from datetime import date
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.app.verification_contract import ClaimScope, envelope, check_envelope
from backend.app.constrained_water_accounting import WaterPolicy, HourlyWaterPlan, evaluate_water_plan
from backend.app.panda_carbon_mrv import PandaCarbonMRVEngine, MRVVerificationRequest
from backend.app.routes.integrated_audit import router


def test_simulation_cannot_mint_or_fabricate_receipts():
    engine = PandaCarbonMRVEngine()
    before = engine.list_projects()[0].model_dump()
    for _ in range(2):
        result = engine.verify_carbon_mrv(MRVVerificationRequest())
        assert result.mintable_tokens == 0
        assert result.polygon_amoy_tx_hash is None and result.ipfs_metadata_cid is None
        assert result.data_mode == "synthetic" and not result.settlement_eligible
    assert engine.list_projects()[0].model_dump() == before


@pytest.mark.parametrize("changes", [{"capacity_m3": -1}, {"reserve_m3": 12000},
    {"energy_wh_per_m3": 1.5}, {"initial_m3": float("nan")}, {"pump_max_m3": 0}, {"initial_m3": 1.0001}])
def test_invalid_policy(changes):
    with pytest.raises(ValueError):
        WaterPolicy(**changes)


def test_shared_identity_and_tampering():
    scope = ClaimScope(asset_id="tank-a", period_start=date(2025,1,1), period_end=date(2025,1,1),
                       claim_type="water_pumping_accounting", units="litres;gCO2")
    a = envelope(scope, {"inputs": {"volume": 1.0000001}}, method="test", data_mode="supplied")
    b = envelope(scope, {"inputs": {"volume": 1.0000002}}, method="test", data_mode="supplied")
    assert a["claim_id"] == b["claim_id"] and a["digest"] != b["digest"]
    assert check_envelope(a)
    a["authorization"]["settlement_eligible"] = True
    assert not check_envelope(a)


def test_export_replay_and_invalid_policy_http():
    app = FastAPI(); app.include_router(router)
    client = TestClient(app)
    plan = {"demand_litres": [1000000]*24, "pumped_litres": [3000000]*5+[0]*16+[3000000]*3,
            "grid_intensity_gco2_kwh": [200]*6+[800]*16+[300]*2}
    payload = {"plan": plan, "asset_id": "tank-a", "operating_day": "2025-01-01", "source_id": "supplied-meter-file"}
    response = client.post("/integrated/water-accounting/report", json=payload)
    assert response.status_code == 200
    document = response.json()
    assert client.post("/integrated/water-accounting/replay", json=document).json()["reproduced"]
    document["payload"]["inputs"]["plan"]["pumped_litres"][0] += 1
    assert not client.post("/integrated/water-accounting/replay", json=document).json()["integrity_valid"]
    assert client.post("/integrated/water-accounting/evaluate", json={"plan": plan, "reserve_m3": None}).status_code == 422


def test_integer_accounting_parity_with_original_javascript():
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "water_accounting" / "boundary_cases.json"
    assert fixture_path.is_file(), f"Missing required water accounting fixture file: {fixture_path}"
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    cases = {c["case_id"]: c for c in payload["cases"]}
    for case_id in ("hardening_pumped_shift", "hardening_zero_pump", "hardening_flat_pump"):
        case = cases[case_id]
        ev = case["inputs"]
        original = case["expected"]
        result = evaluate_water_plan(
            HourlyWaterPlan(
                demand_litres=ev["demand"],
                pumped_litres=ev["pumped"],
                grid_intensity_gco2_kwh=ev["intensity"],
            )
        )
        assert result.eligible == original["eligible"], case_id
        assert result.baseline_co2_grams == original["baselineGrams"], case_id
        assert result.operated_co2_grams == original["operatedGrams"], case_id
        assert result.saved_co2_grams == original["savingGrams"], case_id
