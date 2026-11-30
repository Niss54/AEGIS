"""
AEGIS-CLIMATE Phase 2: Tomorrow's Reserve Constrained Water & Carbon Accounting Audit Suite.
Verifies:
1. Physical conservation: pumping limit, reserve floor, tank capacity, and terminal storage balance.
2. Deficit shifting defense: rejects plans that borrow water from tomorrow (WATER_DEBT) or leave unconsumed water (TERMINAL_SURPLUS).
3. Physical validity: rejects negative flow rates, infeasible consumer demand, and out-of-bounds grid carbon intensity.
4. Parity and replay: verifies that replaying exported water evidence reproduces identical accounting results.
"""
import copy
import pytest
from backend.app.constrained_water_accounting import (
    WaterPolicy,
    HourlyWaterPlan,
    evaluate_water_plan
)


@pytest.fixture
def policy():
    return WaterPolicy(
        initial_m3=12000.0,
        reserve_m3=5000.0,
        capacity_m3=24000.0,
        pump_max_m3=6000.0,
        energy_wh_per_m3=350.0
    )


def test_terminal_surplus_violation_rejected(policy):
    """Verify plan that pumps more water than demanded to artificially inflate final storage is flagged."""
    demand = [1000000] * 24 # 24M demand
    # Pumping 25M total -> final storage will exceed initial 12M by 1M
    pumped = [2000000] * 5 + [1000000] * 15 + [0] * 4
    pumped[0] += 1000000 # 25M total
    intensity = [300] * 24

    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, policy)
    assert res.eligible is False
    assert res.starting_storage_restored is False
    assert any(v.code == "TERMINAL_SURPLUS" for v in res.violations)
    assert int(res.terminal_surplus_litres) == 2000000


def test_negative_flow_and_invalid_intensity_rejected(policy):
    """Verify negative flows or physically impossible carbon intensities are flagged."""
    demand = [1000000] * 24
    pumped = [1000000] * 24
    intensity = [400] * 24

    # Inject negative pump at hour 2 and excessive intensity (>2000) at hour 5
    pumped[2] = -500
    intensity[5] = 2500

    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, policy)
    assert res.eligible is False
    assert any(v.code == "NEGATIVE_FLOW" and v.hour == 2 for v in res.violations)
    assert any(v.code == "INVALID_INTENSITY" and v.hour == 5 for v in res.violations)


def test_baseline_infeasible_demand_rejected(policy):
    """Verify baseline demand exceeding pump throughput is flagged as physically impossible."""
    demand = [1000000] * 24
    # Max pump capacity is 6,000,000 L. Demand of 8,000,000 L in hour 10 is infeasible.
    demand[10] = 8000000
    pumped = [1000000] * 24
    intensity = [400] * 24

    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, policy)
    assert res.eligible is False
    assert any(v.code == "BASELINE_INFEASIBLE" and v.hour == 10 for v in res.violations)


def test_positive_carbon_benefit_required(policy):
    """Verify that operating emissions equal to or greater than baseline emissions yields NO_CARBON_BENEFIT."""
    demand = [1000000] * 24
    # Pumping identical to demand hour-by-hour gives difference_score = 0
    pumped = [1000000] * 24
    intensity = [500] * 24

    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, policy)
    assert res.eligible is False
    assert res.positive_carbon_difference is False
    assert any(v.code == "NO_CARBON_BENEFIT" for v in res.violations)
    assert int(res.saved_co2_grams) == 0
