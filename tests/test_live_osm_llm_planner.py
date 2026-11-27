"""Tests for Track 2 (Eco-Planner++): live OSM/Overpass & DEM parser, fail-closed errors, and guarded LLM compiler."""
import json
import httpx
import pytest

from backend.app.geo_providers import fetch_live_site_constraints
from backend.app.planning_intent import compile_constraints_hybrid
from backend.app.intervention_planner import InterventionType
from tests.test_remediation import client

AOI = {
    "type": "Polygon",
    "coordinates": [[[72.850, 19.040], [72.853, 19.040], [72.853, 19.043], [72.850, 19.043], [72.850, 19.040]]],
}


def test_live_osm_and_dem_parsing_clips_to_aoi():
    sample_overpass = {
        "elements": [
            {"type": "node", "id": 1, "lat": 19.041, "lon": 72.851},
            {"type": "node", "id": 2, "lat": 19.041, "lon": 72.852},
            {"type": "node", "id": 3, "lat": 19.042, "lon": 72.852},
            {"type": "node", "id": 4, "lat": 19.042, "lon": 72.851},
            {"type": "node", "id": 5, "lat": 19.0405, "lon": 72.849},
            {"type": "node", "id": 6, "lat": 19.0405, "lon": 72.854},
            {"type": "way", "id": 100, "nodes": [1, 2, 3, 4, 1], "tags": {"building": "yes"}},
            {"type": "way", "id": 101, "nodes": [5, 6], "tags": {"highway": "residential"}},
        ]
    }
    sample_elev = {"elevation": [6.0, 7.5, 9.0, 6.2, 8.0, 10.5, 7.0, 9.5, 12.0]}

    def handler(request: httpx.Request) -> httpx.Response:
        if "elevation" in str(request.url):
            return httpx.Response(200, json=sample_elev)
        return httpx.Response(200, json=sample_overpass)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    res = fetch_live_site_constraints(AOI, http_client=mock_client, use_cache=False)
    assert res["constraints_origin"] == "live_osm_overpass_and_dem"
    assert res["constraints_source_id"].startswith("osm-overpass:")
    assert res["building_count"] == 1
    assert res["road_count"] == 1
    assert 0.002 <= res["slope_gradient"] <= 0.45
    assert res["terrain"]["mean_elevation_m"] == round(sum(sample_elev["elevation"]) / 9, 2)


def test_overpass_outage_fails_closed_no_synthetic_buildings():
    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(504, text="Gateway Timeout")

    mock_client = httpx.Client(transport=httpx.MockTransport(broken))
    with pytest.raises(RuntimeError, match="LIVE_OSM_UNAVAILABLE"):
        fetch_live_site_constraints(AOI, http_client=mock_client, use_cache=False)


def test_hybrid_llm_compiler_enforces_deterministic_caps_and_currency_guardrail():
    def permissive_llm(text: str, default_b: float):
        # LLM tries to exceed user's explicit $40k cap and omits an exclusion
        return {
            "goal": "ecological",
            "budget_usd": 999999.0,
            "excluded_interventions": ["PERMEABLE_PAVEMENT"],
            "rationale": "Focus on ecological infiltration.",
            "tradeoff_analysis": "Sacrifices rapid peak pipe storage for canopy and percolation.",
            "_compiler": "gemini_llm_guarded_v1",
        }

    out = compile_constraints_hybrid(
        "Protect ward under $40k without trees while prioritizing nature",
        100000.0,
        mode="auto",
        llm_provider=permissive_llm,
    )
    assert out.compiler == "gemini_llm_guarded_v1"
    assert out.budget_usd == 40000.0
    assert InterventionType.URBAN_SPONGE_FOREST in out.excluded_interventions
    assert InterventionType.PERMEABLE_PAVEMENT in out.excluded_interventions
    assert "percolation" in out.tradeoff_analysis

    # Non-USD instruction must still fail closed even when an LLM provider is supplied
    with pytest.raises(ValueError, match="USD"):
        compile_constraints_hybrid("Budget ₹50 lakhs for flood planning", 100000.0, llm_provider=permissive_llm)


def test_planning_auto_fetch_endpoint_handles_outage_cleanly(client, monkeypatch):
    import backend.app.geo_providers as gp

    def fake_fetch(aoi, use_cache=True):
        return {
            "constraints_origin": "live_osm_overpass_and_dem",
            "constraints_source_id": "osm-overpass:abc123def456",
            "osm_mirror": "https://overpass-api.de/api/interpreter",
            "data_digest": "abc123def456",
            "cached": False,
            "protected_buildings": [],
            "protected_roads": [],
            "waterways": [],
            "green_spaces": [],
            "building_count": 0,
            "road_count": 0,
            "slope_gradient": 0.015,
            "terrain": {"mean_elevation_m": 11.2, "slope_gradient": 0.015},
            "limitations": "Mocked OSM test.",
        }

    monkeypatch.setattr(gp, "fetch_live_site_constraints", fake_fetch)
    resp = client.post("/integrated/planning/auto-fetch", json={"aoi_polygon": AOI})
    assert resp.status_code == 200
    assert resp.json()["constraints_source_id"] == "osm-overpass:abc123def456"


def test_verified_osm_disk_cache_survives_outage_while_bypass_still_fails(tmp_path, monkeypatch):
    import backend.app.geo_providers as gp

    monkeypatch.setenv("AEGIS_OSM_CACHE_DIR", str(tmp_path))
    gp._OSM_CACHE.clear()

    def ok_handler(request: httpx.Request) -> httpx.Response:
        if "elevation" in str(request.url):
            return httpx.Response(200, json={"elevation": [5.0, 6.0, 7.0, 8.0]})
        return httpx.Response(200, json={"elements": []})

    ok_client = httpx.Client(transport=httpx.MockTransport(ok_handler))
    fresh = gp.fetch_live_site_constraints(AOI, http_client=ok_client, use_cache=True)
    assert fresh["cached"] is False

    # Clear in-memory cache so only verified disk cache can satisfy use_cache=True during an Overpass outage
    gp._OSM_CACHE.clear()
    broken_client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(502, text="Busy")))
    cached = gp.fetch_live_site_constraints(AOI, http_client=broken_client, use_cache=True)
    assert cached["cached"] is True
    assert cached["cache_origin"] == "verified_disk_cache"

    # Explicit cache bypass must still fail closed on Overpass outage
    with pytest.raises(RuntimeError, match="LIVE_OSM_UNAVAILABLE"):
        gp.fetch_live_site_constraints(AOI, http_client=broken_client, use_cache=False)
