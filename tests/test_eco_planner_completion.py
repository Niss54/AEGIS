"""Eco-Planner clean-room budget compiler, protected geometry, and risk-binding acceptance tests."""
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from shapely.geometry import shape

from backend.app.intervention_planner import InterventionType, SpatialSiteInput, plan_spatial_interventions
from backend.app.planning_intent import compile_constraints
from backend.app.routes.analyze import HISTORICAL_EVENTS
from backend.app.routes.integrated_audit import router


@pytest.mark.parametrize(
    "instruction,expected_budget,expected_goal,expected_exclusions",
    [
        ("Reduce flooding under $50k", 50000.0, "flood", []),
        ("Reduce flooding under $ 50k", 50000.0, "flood", []),
        ("Reduce flooding under 50k USD", 50000.0, "flood", []),
        ("Reduce flooding under $50,000", 50000.0, "flood", []),
        ("Reduce flooding under USD 50,000", 50000.0, "flood", []),
        ("Reduce flooding under 50,000 USD", 50000.0, "flood", []),
        ("Reduce flooding under $50,000 USD", 50000.0, "flood", []),
        ("Reduce flooding under 50k dollars", 50000.0, "flood", []),
        ("Reduce flooding under 50 thousand USD", 50000.0, "flood", []),
        ("Reduce flooding under 50k", 50000.0, "flood", []),
        ("Ecological tree planting under $1.5m without bioswales", 100000.0, "ecological", [InterventionType.BIOSWALE]),
        ("Balanced drainage for 50mm storm under $45,500 without sluice gates", 45500.0, "balanced", [InterventionType.AUTOMATED_SLUICE_GATE]),
        ("Balanced plan avoiding retention basins and permeable pavement", 100000.0, "balanced", [InterventionType.RETENTION_BASIN, InterventionType.PERMEABLE_PAVEMENT]),
    ],
)
def test_budget_compiler_parses_all_documented_usd_formats_and_exclusions(
    instruction, expected_budget, expected_goal, expected_exclusions
):
    parsed = compile_constraints(instruction, 100000.0)
    assert parsed.budget_usd == expected_budget
    assert parsed.goal == expected_goal
    assert parsed.excluded_interventions == expected_exclusions


@pytest.mark.parametrize(
    "instruction",
    [
        "Flood protection under $50,00",
        "Flood protection under 50,00 USD",
        "Flood protection under $-50",
        "Flood protection under USD -50",
        "Flood protection budget of -500",
        "Flood protection under $0",
        "Flood protection under 0 USD",
        "Flood protection under $50k and $60k",
        "Flood protection for INR 50000",
        "Flood protection under €50,000",
        "Flood protection under £40k",
        "Flood protection under 5 lakh",
        "Flood protection under $fifty thousand",
        "Flood protection under $50e3",
        "Flood protection under $50 billion",
        "Flood protection under 50000 USD and 20000 CAD",
        "Flood protection under $50xyz",
        "Improve the neighborhood quickly",
    ],
)
def test_budget_compiler_rejects_ambiguous_negative_malformed_or_non_usd(instruction):
    with pytest.raises(ValueError):
        compile_constraints(instruction, 100000.0)


def test_road_and_building_subtraction_keeps_valid_non_overlapping_polygons():
    aoi = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 100], [0, 100], [0, 0]]]}
    building = {"type": "Polygon", "coordinates": [[[40, 40], [60, 40], [60, 60], [40, 60], [40, 40]]]}
    road = {"type": "LineString", "coordinates": [[0, 25], [100, 25]]}
    inp = SpatialSiteInput(
        site_id="planar-ward",
        coordinate_system="LOCAL_METRES",
        constraints_source_id="municipal-gis-cadastre-v1",
        aoi_polygon=aoi,
        protected_buildings=[building],
        protected_roads=[road],
        budget_usd=35000.0,
        planner_intent="flood",
        excluded_interventions=[InterventionType.RETENTION_BASIN],
    )
    plan = plan_spatial_interventions(inp)
    assert plan.budget_allocated_usd <= 35000.0
    assert plan.data_mode == "modeled"
    assert plan.settlement_eligible is False
    assert plan.candidates
    b_shape = shape(building)
    r_buf = shape(road).buffer(3.0)
    for idx, c in enumerate(plan.candidates):
        g = shape(c.geometry)
        assert g.geom_type in ("Polygon", "MultiPolygon")
        assert c.intervention_type != InterventionType.RETENTION_BASIN
        assert c.no_demolition_verified is True
        assert g.intersection(b_shape).area < 1e-6
        assert g.intersection(r_buf).area < 1e-6
        for other in plan.candidates[idx + 1 :]:
            assert g.intersection(shape(other.geometry)).area < 1e-6


def test_missing_infrastructure_inventory_disables_no_demolition_verification():
    aoi = {"type": "Polygon", "coordinates": [[[0, 0], [50, 0], [50, 50], [0, 50], [0, 0]]]}
    plan = plan_spatial_interventions(
        SpatialSiteInput(site_id="unverified-site", coordinate_system="LOCAL_METRES", aoi_polygon=aoi, budget_usd=20000.0)
    )
    assert plan.candidates
    assert all(c.no_demolition_verified is False for c in plan.candidates)


def test_planning_from_risk_overrides_supplied_depth_and_binds_digest(monkeypatch):
    snapshot = {"event_id": "risk-ward-01", "lat": 19.0415, "lon": 72.8515, "agent2": {"waterlogging_depth_cm": 82}}
    monkeypatch.setitem(HISTORICAL_EVENTS, "risk-ward-01", SimpleNamespace(model_dump=lambda **kw: snapshot))
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    resp = client.post(
        "/integrated/planning/from-risk/risk-ward-01",
        json={
            "site_id": "ward-01",
            "coordinate_system": "EPSG:4326",
            "constraints_source_id": "ward-cadastre",
            "aoi_polygon": {"type": "Polygon", "coordinates": [[[72.85, 19.04], [72.853, 19.04], [72.853, 19.043], [72.85, 19.043], [72.85, 19.04]]]},
            "protected_buildings": [],
            "protected_roads": [],
            "waterlogging_depth_cm": 5.0,
            "budget_usd": 40000.0,
            "planner_intent": "balanced",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["assumptions"]["waterlogging_depth_cm"] == 82
    assert body["risk_input_mode"] == "modeled_server_event"
    assert body["risk_source"]["digest"] == body["assumptions"]["risk_event_digest"]
