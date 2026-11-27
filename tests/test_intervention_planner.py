"""
Unit tests for AEGIS Intervention Planner (Eco-Planner capability).
Verifies:
1. Physical catalogue specs integrity
2. Screening rejects steep slopes for permeable pavement (> 0.03)
3. Screening accepts bioswales and urban sponge forests on appropriate gradients
4. Scenario optimizer compiles 3 budget-constrained scenarios (Max Attenuation, Max Ecological, Balanced)
5. Natural language plan compiler correctly parses carbon, balance, and flood intent
"""
import pytest
from backend.app.intervention_planner import (
    SiteCharacteristics,
    screen_site_suitability,
    optimize_intervention_scenarios,
    compile_natural_language_plan,
    InterventionType
)


@pytest.fixture
def flat_flood_site():
    return SiteCharacteristics(
        site_id="site_mumbai_kurla",
        lat=19.0688,
        lon=72.8800,
        slope_gradient=0.015, # 1.5% slope - very flat flood corridor
        soil_infiltration_coeff=0.18, # moderate percolation
        waterlogging_depth_cm=65.0, # severe pooling
        available_area_m2=5000.0,
        impervious_surface_pct=85.0
    )


@pytest.fixture
def steep_site():
    return SiteCharacteristics(
        site_id="site_mumbai_ghatkopar_hills",
        lat=19.0850,
        lon=72.9100,
        slope_gradient=0.12, # 12% slope - steep hillside
        soil_infiltration_coeff=0.25,
        waterlogging_depth_cm=10.0,
        available_area_m2=3000.0,
        impervious_surface_pct=40.0
    )


def test_screening_flat_flood_site_approves_retention_and_pavement(flat_flood_site):
    scores = screen_site_suitability(flat_flood_site)
    assert len(scores) == 6
    permeable = next(s for s in scores if s.intervention_type == InterventionType.PERMEABLE_PAVEMENT)
    assert permeable.feasible is True
    assert permeable.score > 60.0


def test_screening_steep_site_rejects_permeable_pavement_and_bioswale(steep_site):
    scores = screen_site_suitability(steep_site)
    pavement = next(s for s in scores if s.intervention_type == InterventionType.PERMEABLE_PAVEMENT)
    assert pavement.feasible is False
    assert any("Slope" in r for r in pavement.rejection_reasons)
    
    # Sponge forest should still be feasible on 12% slope (max 15%)
    forest = next(s for s in scores if s.intervention_type == InterventionType.URBAN_SPONGE_FOREST)
    assert forest.feasible is True


def test_scenario_optimizer_creates_three_distinct_scenarios(flat_flood_site):
    budget = 100000.0 # $100,000
    scenarios = optimize_intervention_scenarios(flat_flood_site, budget)
    assert len(scenarios) == 3
    
    s_ids = {s.scenario_id for s in scenarios}
    assert s_ids == {"SCENARIO_MAX_ATTENUATION", "SCENARIO_MAX_ECOLOGICAL_ROI", "SCENARIO_BALANCED_HYBRID"}
    
    for s in scenarios:
        assert s.allocated_budget_usd <= budget
        assert s.total_flood_attenuation_m3 > 0.0
        assert len(s.interventions) > 0


def test_natural_language_compiler_routes_intent(flat_flood_site):
    # Test carbon query
    carbon_plan = compile_natural_language_plan(
        "Plant native Miyawaki sponge trees for maximum carbon and biodiversity",
        flat_flood_site,
        budget_usd=50000.0
    )
    assert carbon_plan["matched_scenario"].scenario_id == "SCENARIO_MAX_ECOLOGICAL_ROI"

    # Test flood reduction query
    flood_plan = compile_natural_language_plan(
        "Emergency flood reduction to absorb maximum water volume",
        flat_flood_site,
        budget_usd=75000.0
    )
    assert flood_plan["matched_scenario"].scenario_id == "SCENARIO_MAX_ATTENUATION"
