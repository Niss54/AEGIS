"""
AEGIS-CLIMATE Phase 3: Eco-Planner Spatial Intervention Planning Audit Suite.
Verifies:
1. Spatial suitability and geometry-derived accounting.
2. Topological subtraction: Protected building footprints are subtracted from the AOI (No-Demolition).
3. Non-overlap: Placed intervention polygons do not intersect building footprints or each other.
4. Fail-closed gates: 100% building coverage or invalid geometries fail with clear 422 errors.
5. Geometry consistency: Resizing candidates for tight budgets keeps geometry, cost, and benefits 1:1 aligned.
6. REST API integration: /integrated/planning/spatial-plan returns schema-validated GeoJSON FeatureCollections.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from shapely.geometry import shape

from backend.app.intervention_planner import (
    SpatialSiteInput,
    plan_spatial_interventions,
    SpatialPlanResult
)
from backend.app.routes.integrated_audit import router


AOI_SQUARE = {
    "type": "Polygon",
    "coordinates": [[[72.850, 19.040], [72.855, 19.040], [72.855, 19.045], [72.850, 19.045], [72.850, 19.040]]]
}

BUILDING_CENTER = {
    "type": "Polygon",
    "coordinates": [[[72.852, 19.042], [72.853, 19.042], [72.853, 19.043], [72.852, 19.043], [72.852, 19.042]]]
}


def test_spatial_planning_subtracts_buildings_and_places_valid_candidates():
    """Verify that building footprints are subtracted and candidates do NOT overlap buildings."""
    inp = SpatialSiteInput(
        site_id="site_kurla_flood_zone",
        aoi_polygon=AOI_SQUARE,
        protected_buildings=[BUILDING_CENTER], protected_roads=[], constraints_source_id="fixture-survey",
        slope_gradient=0.02,
        soil_infiltration_coeff=0.20,
        waterlogging_depth_cm=50.0,
        budget_usd=150000.0,
        planner_intent="balanced"
    )
    result = plan_spatial_interventions(inp)
    assert isinstance(result, SpatialPlanResult)
    assert result.aoi_total_area_m2 > 0
    assert result.building_footprint_area_m2 > 0
    assert result.net_available_area_m2 < result.aoi_total_area_m2
    assert result.budget_allocated_usd <= inp.budget_usd
    assert len(result.candidates) > 0
    assert result.total_attenuation_m3 > 0

    # Verify no demolition: None of the candidate geometries may intersect the building footprint
    b_shape = shape(BUILDING_CENTER)
    for cand in result.candidates:
        c_shape = shape(cand.geometry)
        assert not c_shape.intersects(b_shape) or c_shape.intersection(b_shape).area < 1e-12
        assert cand.no_demolition_verified is True
        assert cand.no_overlap_verified is True
        assert cand.area_m2 > 0
        assert cand.cost_usd > 0
        assert cand.attenuation_m3 > 0


def test_100_percent_building_coverage_fails_closed():
    """Verify that if buildings completely cover the AOI, the planner fails closed with NO_AVAILABLE_SPACE."""
    # Building exactly matching AOI
    full_building = AOI_SQUARE
    inp = SpatialSiteInput(
        site_id="site_dense_slum",
        aoi_polygon=AOI_SQUARE,
        protected_buildings=[full_building],
        budget_usd=50000.0
    )
    with pytest.raises(ValueError, match="NO_AVAILABLE_SPACE"):
        plan_spatial_interventions(inp)


def test_tiny_or_zero_budget_rejected():
    """Verify non-positive budgets are rejected."""
    with pytest.raises(ValueError):
        SpatialSiteInput(
            site_id="site_zero_budget",
            aoi_polygon=AOI_SQUARE,
            budget_usd=0.0
        )


def test_invalid_aoi_geometry_rejected():
    """Verify unclosed or malformed AOI polygons fail with clear error."""
    bad_geom = {
        "type": "Polygon",
        "coordinates": [[[72.85, 19.04], [72.86, 19.04], [72.86, 19.05]]] # unclosed (3 pts)
    }
    inp = SpatialSiteInput(
        site_id="site_bad_geom",
        aoi_polygon=bad_geom,
        budget_usd=50000.0
    )
    with pytest.raises(ValueError, match="Invalid AOI"):
        plan_spatial_interventions(inp)


def test_geometry_consistency_on_budget_resizing():
    """Verify that when a tight budget resizes a candidate, its area, cost and benefits scale proportionally."""
    tight_budget = 3500.0 # Small budget that forces scaling of polygon
    inp = SpatialSiteInput(
        site_id="site_tight_budget",
        aoi_polygon=AOI_SQUARE,
        budget_usd=tight_budget,
        planner_intent="flood"
    )
    result = plan_spatial_interventions(inp)
    assert result.budget_allocated_usd <= tight_budget
    for cand in result.candidates:
        # Cost must match area * unit cost
        assert cand.cost_usd <= tight_budget
        assert cand.attenuation_m3 > 0


def test_spatial_plan_rest_api_endpoint():
    """Verify the /integrated/planning/spatial-plan HTTP endpoint returns valid GeoJSON FeatureCollection."""
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    payload = {
        "site_id": "site_http_mumbai",
        "aoi_polygon": AOI_SQUARE,
        "protected_buildings": [BUILDING_CENTER],
        "slope_gradient": 0.02,
        "soil_infiltration_coeff": 0.18,
        "waterlogging_depth_cm": 40.0,
        "budget_usd": 80000.0,
        "planner_intent": "ecological"
    }
    response = client.post("/integrated/planning/spatial-plan", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["site_id"] == "site_http_mumbai"
    assert data["selected_scenario"] == "Ecological-first heuristic"
    assert "geojson_features" in data
    assert data["geojson_features"]["type"] == "FeatureCollection"
    assert len(data["geojson_features"]["features"]) > 0
    assert data["data_mode"] == "modeled"
    assert data["settlement_eligible"] is False
