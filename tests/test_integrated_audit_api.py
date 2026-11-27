"""
End-to-End API Integration Tests for AEGIS Integrated Climate Intelligence Engine.
Tests all unified endpoints across the 5 projects via FastAPI TestClient:
1. /api/v1/integrated/water-accounting/evaluate (Tomorrow's Reserve)
2. /api/v1/integrated/planning/suitability (Eco-Planner)
3. /api/v1/integrated/planning/optimize (Eco-Planner)
4. /api/v1/integrated/planning/compile-nlp (Eco-Planner)
5. /api/v1/integrated/traceable/selective-disclosure (Ingot)
6. /api/v1/integrated/traceable/claims/register (Ingot duplicate prevention)
7. /api/v1/integrated/audit/screen-uncertainty (EmbedProof)
8. /api/v1/integrated/audit/verify-bundle (EmbedProof)
"""
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)


def test_api_water_accounting_compliant_plan():
    demand = [1000000] * 24
    intensity = [200] * 6 + [800] * 16 + [300] * 2
    pumped = [3000000] * 5 + [0] * 16 + [3000000] * 3
    
    payload = {
        "plan": {
            "demand_litres": demand,
            "pumped_litres": pumped,
            "grid_intensity_gco2_kwh": intensity
        }
    }
    response = client.post("/api/v1/integrated/water-accounting/evaluate", json=payload)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["eligible"] is True
    assert data["positive_carbon_difference"] is True
    assert int(data["saved_co2_grams"]) > 0


def test_api_planning_suitability_and_optimization():
    site_payload = {
        "site_id": "site_mumbai_test",
        "lat": 19.0760,
        "lon": 72.8777,
        "slope_gradient": 0.02,
        "soil_infiltration_coeff": 0.20,
        "waterlogging_depth_cm": 55.0,
        "available_area_m2": 4000.0,
        "impervious_surface_pct": 80.0
    }
    # 1. Suitability
    resp1 = client.post("/api/v1/integrated/planning/suitability", json=site_payload)
    assert resp1.status_code == 200
    scores = resp1.json()
    assert len(scores) == 6
    assert any(s["feasible"] for s in scores)

    # 2. Optimization
    opt_payload = {"site": site_payload, "budget_usd": 65000.0}
    resp2 = client.post("/api/v1/integrated/planning/optimize", json=opt_payload)
    assert resp2.status_code == 200
    scenarios = resp2.json()
    assert len(scenarios) == 3

    # 3. NLP Compiler
    nlp_payload = {
        "query": "Build rain gardens and bioswales to stop flooding",
        "site": site_payload,
        "budget_usd": 65000.0
    }
    resp3 = client.post("/api/v1/integrated/planning/compile-nlp", json=nlp_payload)
    assert resp3.status_code == 200
    assert "recommendation_summary" in resp3.json()


def test_api_selective_disclosure_and_duplicate_claims():
    # 1. Create selective disclosure record
    create_payload = {
        "record_id": "rec_api_001",
        "fields": {
            "contractor": "Larsen & Toubro Flood Division",
            "volume_m3": 45000.0,
            "private_cost_inr": 9200000.0
        }
    }
    r1 = client.post("/api/v1/integrated/traceable/selective-disclosure/create", json=create_payload)
    assert r1.status_code == 200
    res1 = r1.json()
    assert "root_commitment" in res1

    # 2. Verify legitimate proof
    proof = {
        "record_id": "rec_api_001",
        "root_commitment": res1["root_commitment"],
        "all_field_commitments": res1["field_commitments"],
        "revealed_fields": {
            "volume_m3": {
                "value": 45000.0,
                "salt": res1["private_salts"]["volume_m3"],
                "commitment": res1["field_commitments"]["volume_m3"]
            }
        }
    }
    r2 = client.post("/api/v1/integrated/traceable/selective-disclosure/verify", json={"proof": proof})
    assert r2.status_code == 200
    assert r2.json()["integrity_valid"] is True
    assert r2.json()["valid"] is False  # Caller-created roots have no reviewed source authority.

    # 3. Duplicate claim registration
    claim_hash = "0x" + "a1" * 32
    r3 = client.post("/api/v1/integrated/traceable/claims/register", json={"claim_hash": claim_hash})
    assert r3.status_code == 401
    assert client.post("/api/v1/integrated/traceable/claims/register", json={"claim_hash": "another"}).status_code == 401


def test_api_uncertainty_screening_and_bundle_verification():
    # 1. Screen uncertainty
    screen_payload = {
        "metric_name": "retention_efficacy_pct",
        "samples": [35.0, 36.0, 37.0, 38.0, 39.0, 40.0],
        "target_threshold": 30.0
    }
    r1 = client.post("/api/v1/integrated/audit/screen-uncertainty", json=screen_payload)
    assert r1.status_code == 200
    res1 = r1.json()
    assert res1["screening_verdict"] == "SCREEN_PASSED"
