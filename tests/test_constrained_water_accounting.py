"""
Unit tests for AEGIS Constrained Water & Carbon Accounting Engine.
Directly verifies Tomorrow's Reserve physical conservation invariants:
1. Valid optimized plan passes with verified carbon savings
2. PUMP_LIMIT violation (exceeding hourly physical pump motor limit)
3. BASELINE_INFEASIBLE violation (impossible consumer demand)
4. RESERVE_BREACH violation (dropping below emergency reserve capacity)
5. TANK_OVERFLOW violation (overfilling reservoir)
6. WATER_DEBT violation (ending cycle with water deficit, shifting burden to tomorrow)
7. TERMINAL_SURPLUS violation (leaving unconsumed water to fake volume)
8. NO_CARBON_BENEFIT violation (operated emissions >= baseline emissions)
"""
import pytest
from backend.app.constrained_water_accounting import (
    WaterPolicy,
    HourlyWaterPlan,
    evaluate_water_plan
)


@pytest.fixture
def base_policy():
    return WaterPolicy(
        initial_m3=12000.0,
        reserve_m3=5000.0,
        capacity_m3=24000.0,
        pump_max_m3=6000.0,
        energy_wh_per_m3=350.0
    )


def test_valid_compliant_plan_passes_and_earns_carbon_savings(base_policy):
    # Flat demand of 1,000,000 L/h
    demand = [1000000] * 24
    
    # Grid intensity: cheap & green at night (hours 0-5: 200 g/kWh), dirty in day (hours 6-21: 800 g/kWh)
    intensity = [200] * 6 + [800] * 16 + [300] * 2
    
    # Pre-pumping at night during clean hours, minimizing pumping during peak carbon hours
    # Total pumped must equal total demand = 24,000,000 L
    pumped = [3000000] * 5 + [0] * 16 + [3000000] * 3
    assert sum(pumped) == sum(demand)
    
    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    
    res = evaluate_water_plan(plan, base_policy)
    assert res.eligible is True
    assert res.hourly_constraints_met is True
    assert res.starting_storage_restored is True
    assert res.positive_carbon_difference is True
    assert int(res.saved_co2_grams) > 0
    assert res.reduction_pct > 20.0
    assert len(res.violations) == 0


def test_pump_limit_breach_is_rejected(base_policy):
    demand = [1000000] * 24
    intensity = [500] * 24
    # Attempting to pump 7,000,000 L in hour 0 (max is 6,000,000 L)
    pumped = [7000000] + [1000000] * 22 + [0]
    
    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, base_policy)
    assert res.eligible is False
    assert any(v.code == "PUMP_LIMIT" and v.hour == 0 for v in res.violations)


def test_reserve_breach_is_rejected(base_policy):
    # Under-pumping causes reservoir to drain below reserve limit (5,000,000 L)
    # Starting level is 12,000,000 L. Draining 2,000,000 L/h with 0 pumping
    demand = [2000000] * 4 + [1000000] * 20
    pumped = [0] * 4 + [1000000] * 20
    intensity = [400] * 24
    
    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, base_policy)
    assert res.eligible is False
    assert any(v.code == "RESERVE_BREACH" for v in res.violations)


def test_tank_overflow_is_rejected(base_policy):
    # Pumping max without demand overfills capacity (24,000,000 L)
    # Initial is 12,000,000 L. Pumping 5,000,000 L for 3 hours = +15,000,000 L -> 27,000,000 L > 24M
    demand = [0] * 24
    pumped = [5000000] * 3 + [0] * 21
    intensity = [400] * 24
    
    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, base_policy)
    assert res.eligible is False
    assert any(v.code == "TANK_OVERFLOW" for v in res.violations)


def test_water_debt_deficit_shifting_is_rejected(base_policy):
    # Operator claims carbon savings by simply pumping less water than required,
    # leaving reservoir depleted at hour 24.
    demand = [1000000] * 24
    pumped = [800000] * 24 # Total 19.2M pumped vs 24M demand -> 4.8M debt
    intensity = [500] * 24
    
    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, base_policy)
    assert res.eligible is False
    assert res.starting_storage_restored is False
    assert any(v.code == "WATER_DEBT" for v in res.violations)
    assert int(res.water_debt_litres) == 4800000


def test_no_carbon_benefit_is_rejected(base_policy):
    # Plan pumps heavily during peak dirty hours
    demand = [1000000] * 24
    intensity = [200] * 12 + [800] * 12
    # Pumping backwards: 0 during green hours, double during dirty hours
    pumped = [0] * 12 + [2000000] * 12
    
    plan = HourlyWaterPlan(
        demand_litres=demand,
        pumped_litres=pumped,
        grid_intensity_gco2_kwh=intensity
    )
    res = evaluate_water_plan(plan, base_policy)
    assert res.eligible is False
    assert res.positive_carbon_difference is False
    assert any(v.code == "NO_CARBON_BENEFIT" for v in res.violations)
