"""Tomorrow's Reserve (PumpProof) standalone fixture parity, rounding, boundary, and workflow acceptance tests."""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.constrained_water_accounting import HourlyWaterPlan, WaterPolicy, evaluate_water_plan
from backend.app.routes.integrated_audit import WaterReportRequest, router, water_document


FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "water_accounting"
EVIDENCE_50_FILE = FIXTURES_DIR / "evidence_50_cases.json"
BOUNDARY_CASES_FILE = FIXTURES_DIR / "boundary_cases.json"


def _load_fixture_cases(path: Path, expected_count: int) -> list[dict]:
    assert path.is_file(), f"Missing required water accounting fixture file: {path}"
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases = payload.get("cases")
    assert isinstance(cases, list) and len(cases) == expected_count, (
        f"Expected {expected_count} cases in {path}, got {len(cases) if isinstance(cases, list) else type(cases).__name__}"
    )
    return cases


def test_all_50_donor_evidence_fixtures_match_accounting_and_refusals():
    cases = _load_fixture_cases(EVIDENCE_50_FILE, 50)
    eligible_count = 0
    debt_count = 0
    no_benefit_count = 0

    for case in cases:
        case_id = case["case_id"]
        p = case["policy"]
        ev = case["inputs"]
        expected = case["expected"]
        policy = WaterPolicy(
            initial_m3=p["initialM3"],
            reserve_m3=p["reserveM3"],
            capacity_m3=p["capacityM3"],
            pump_max_m3=p["pumpMaxM3"],
            energy_wh_per_m3=p["energyWhPerM3"],
        )
        res = evaluate_water_plan(
            HourlyWaterPlan(demand_litres=ev["demand"], pumped_litres=ev["pumped"], grid_intensity_gco2_kwh=ev["intensity"]),
            policy,
        )
        assert res.eligible == expected["eligible"], case_id
        assert res.baseline_score == expected["baselineScore"], case_id
        assert res.operated_score == expected["operatedScore"], case_id
        assert res.difference_score == expected["differenceScore"], case_id
        assert res.baseline_co2_grams == expected["baselineGrams"], case_id
        assert res.operated_co2_grams == expected["operatedGrams"], case_id
        assert res.water_debt_litres == expected["waterDebtLitres"], case_id
        assert res.terminal_surplus_litres == expected["terminalSurplusLitres"], case_id
        assert res.storage_trajectory_litres == expected["storageLitres"], case_id
        assert [v.code for v in res.violations] == expected["violationCodes"], case_id
        if int(expected["differenceScore"]) > 0:
            assert res.saved_co2_grams == expected["savingGrams"], case_id
        else:
            # Deliberate AEGIS hardening: negative savings clamp saved_co2_grams to "0" while keeping signed difference_score.
            assert res.saved_co2_grams == "0", case_id

        if res.eligible:
            eligible_count += 1
        elif any(v.code == "WATER_DEBT" for v in res.violations):
            debt_count += 1
        elif any(v.code == "NO_CARBON_BENEFIT" for v in res.violations):
            no_benefit_count += 1

    assert eligible_count == 22
    assert debt_count == 25
    assert no_benefit_count == 3


def test_donor_subgram_rounding_and_evm_boundary_cases():
    cases = {c["case_id"]: c for c in _load_fixture_cases(BOUNDARY_CASES_FILE, 6)}
    for case_id in ("subgram_2001", "subgram_1999", "boundary_1x2000_vs_1x1999"):
        case = cases[case_id]
        p = case["policy"]
        ev = case["inputs"]
        expected = case["expected"]
        policy = WaterPolicy(
            initial_m3=p["initialM3"],
            reserve_m3=p["reserveM3"],
            capacity_m3=p["capacityM3"],
            pump_max_m3=p["pumpMaxM3"],
            energy_wh_per_m3=p["energyWhPerM3"],
        )
        res = evaluate_water_plan(
            HourlyWaterPlan(demand_litres=ev["demand"], pumped_litres=ev["pumped"], grid_intensity_gco2_kwh=ev["intensity"]),
            policy,
        )
        assert res.baseline_co2_grams == expected["baselineGrams"], case_id
        assert res.operated_co2_grams == expected["operatedGrams"], case_id
        assert res.saved_co2_grams == expected["savingGrams"], case_id
        assert res.positive_carbon_difference == expected["positiveCarbonDifference"], case_id
        assert res.eligible == expected["eligible"], case_id
    assert cases["subgram_2001"]["expected"]["savingGrams"] == "1"
    assert cases["subgram_1999"]["expected"]["savingGrams"] == "0"


def test_water_report_preserves_supplied_boundary_and_rejects_bool_inputs():
    with pytest.raises(Exception):
        HourlyWaterPlan(demand_litres=[True] * 24, pumped_litres=[1] * 24, grid_intensity_gco2_kwh=[100] * 24)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    doc = water_document(
        WaterReportRequest(
            asset_id="supply-tank-demo",
            operating_day="2020-02-04",
            source_id="donor-fixture-not-live-meter",
            plan={
                "demand_litres": [1000000] * 24,
                "pumped_litres": [3000000] * 5 + [0] * 16 + [3000000] * 3,
                "grid_intensity_gco2_kwh": [200] * 6 + [800] * 16 + [300] * 2,
            },
        )
    )
    assert doc["data_mode"] == "supplied"
    assert doc["authorization"]["settlement_eligible"] is False
    replay = client.post("/integrated/water-accounting/replay", json=doc).json()
    assert replay["reproduced"] is True
    assert replay["settlement_eligible"] is False

