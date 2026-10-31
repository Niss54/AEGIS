"""
AEGIS-CLIMATE Constrained Water Balance & Carbon Accounting Engine
Ported and synthesized from Tomorrow's Reserve (pumpproof accounting).

Enforces strict physical conservation laws and rejects invalid or deceptive plans:
- PUMP_LIMIT: Hourly pumping exceeds pump motor throughput
- BASELINE_INFEASIBLE: Baseline demand exceeds physical capacity
- INVALID_INTENSITY: Carbon intensity out of physical bounds (> 2000 gCO2/kWh)
- RESERVE_BREACH: Tank / reservoir storage drops below emergency reserve limit
- TANK_OVERFLOW: Pumping exceeds maximum reservoir capacity
- WATER_DEBT: Final water level < initial water level (borrowing water from tomorrow to fake savings today)
- TERMINAL_SURPLUS: Unconsumed excess water stored at end of cycle
- NO_CARBON_BENEFIT: Operated carbon emissions >= baseline emissions

Uses authoritative integer (milli-units / litres) arithmetic to prevent floating point arbitrage.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Tuple
from pydantic import BaseModel, Field as PydanticField, StrictInt, ConfigDict


@dataclass(frozen=True)
class WaterPolicy:
    """Reservoir and pumping station physical constraints."""
    initial_m3: float = 12000.0     # Starting water volume (m3)
    reserve_m3: float = 5000.0      # Minimum emergency reserve volume (m3)
    capacity_m3: float = 24000.0    # Maximum tank capacity (m3)
    pump_max_m3: float = 6000.0     # Maximum hourly pumping throughput (m3/h)
    energy_wh_per_m3: float = 350.0 # Specific energy consumption (Wh per m3 lifted)

    def __post_init__(self):
        values = (self.initial_m3, self.reserve_m3, self.capacity_m3, self.pump_max_m3, self.energy_wh_per_m3)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
            raise ValueError("Policy values must be finite numbers")
        if not (0 <= self.reserve_m3 < self.initial_m3 <= self.capacity_m3 <= 100000):
            raise ValueError("Require 0 <= reserve < initial <= capacity <= 100000 m3")
        if not (0 < self.pump_max_m3 <= 20000 and 1 <= self.energy_wh_per_m3 <= 5000):
            raise ValueError("Pump/energy policy outside supported bounds")
        if self.energy_wh_per_m3 != int(self.energy_wh_per_m3):
            raise ValueError("Energy coefficient must use whole Wh/m3")
        if any(abs(v * 1000 - round(v * 1000)) > 1e-7 for v in values[:4]):
            raise ValueError("Water policy must be specified to whole litres")


class HourlyWaterPlan(BaseModel):
    """24-hour demand, pump schedule, and grid carbon intensity."""
    model_config = ConfigDict(extra="forbid")
    demand_litres: List[StrictInt] = PydanticField(..., min_length=24, max_length=24)
    pumped_litres: List[StrictInt] = PydanticField(..., min_length=24, max_length=24)
    grid_intensity_gco2_kwh: List[StrictInt] = PydanticField(..., min_length=24, max_length=24)


class ConstraintViolation(BaseModel):
    hour: int
    code: str
    detail: str


class WaterAccountingResult(BaseModel):
    data_mode: str = "supplied"
    method_version: str = "aegis-water-accounting-v1"
    settlement_eligible: bool = False
    scope: str = "Retrospective supply-tank accounting; not a flood-drainage model or measured avoided emissions."
    eligible: bool
    violations: List[ConstraintViolation]
    hourly_constraints_met: bool
    starting_storage_restored: bool
    positive_carbon_difference: bool
    baseline_score: str
    operated_score: str
    difference_score: str
    baseline_co2_grams: str
    operated_co2_grams: str
    saved_co2_grams: str
    initial_litres: str
    final_litres: str
    minimum_litres: str
    maximum_litres: str
    total_pumped_litres: str
    water_debt_litres: str
    terminal_surplus_litres: str
    storage_trajectory_litres: List[str]
    peak_hourly_kw: float
    total_energy_kwh: float
    reduction_pct: float


def evaluate_water_plan(plan: HourlyWaterPlan, policy: WaterPolicy = WaterPolicy()) -> WaterAccountingResult:
    """
    Evaluates a 24-hour municipal or flood water pumping plan against physical constraints.
    Rejects water debt, tank overflow, reserve breach, and cosmetic carbon claims.
    """
    initial_litres = int(round(policy.initial_m3 * 1000))
    reserve_litres = int(round(policy.reserve_m3 * 1000))
    capacity_litres = int(round(policy.capacity_m3 * 1000))
    max_pump_litres = int(round(policy.pump_max_m3 * 1000))
    wh_factor = int(round(policy.energy_wh_per_m3))

    level = initial_litres
    storage: List[int] = [level]
    violations: List[ConstraintViolation] = []

    baseline_score = 0
    operated_score = 0
    total_pumped = 0

    for h in range(24):
        d = plan.demand_litres[h]
        p = plan.pumped_litres[h]
        i = plan.grid_intensity_gco2_kwh[h]

        if p < 0 or d < 0:
            violations.append(ConstraintViolation(hour=h, code="NEGATIVE_FLOW", detail=f"Hour {h}: negative flow rate detected."))
        if p > max_pump_litres:
            violations.append(ConstraintViolation(hour=h, code="PUMP_LIMIT", detail=f"Hour {h}: pumped {p}L exceeds physical capacity {max_pump_litres}L."))
        if d > max_pump_litres:
            violations.append(ConstraintViolation(hour=h, code="BASELINE_INFEASIBLE", detail=f"Hour {h}: baseline demand {d}L exceeds pump capacity {max_pump_litres}L."))
        if i > 2000 or i < 0:
            violations.append(ConstraintViolation(hour=h, code="INVALID_INTENSITY", detail=f"Hour {h}: grid carbon intensity {i} gCO2/kWh is physically invalid."))

        level += (p - d)
        storage.append(level)
        total_pumped += p
        baseline_score += d * i
        operated_score += p * i

        if level < reserve_litres:
            violations.append(ConstraintViolation(
                hour=h,
                code="RESERVE_BREACH",
                detail=f"Hour {h}: reservoir storage {level}L dropped below emergency reserve buffer {reserve_litres}L."
            ))
        if level > capacity_litres:
            violations.append(ConstraintViolation(
                hour=h,
                code="TANK_OVERFLOW",
                detail=f"Hour {h}: reservoir storage {level}L breached maximum tank capacity {capacity_litres}L."
            ))

    # Boundary conditions at end of 24h cycle
    if level < initial_litres:
        violations.append(ConstraintViolation(
            hour=24,
            code="WATER_DEBT",
            detail=f"Terminal water debt: final level {level}L is less than initial {initial_litres}L (deficit shifted to tomorrow)."
        ))
    if level > initial_litres:
        violations.append(ConstraintViolation(
            hour=24,
            code="TERMINAL_SURPLUS",
            detail=f"Terminal surplus: final level {level}L exceeds initial {initial_litres}L (artificial inflation of stored volume)."
        ))
    if operated_score >= baseline_score:
        violations.append(ConstraintViolation(
            hour=24,
            code="NO_CARBON_BENEFIT",
            detail=f"Operated carbon score {operated_score} >= baseline score {baseline_score}. No genuine emissions reduction."
        ))

    difference_score = baseline_score - operated_score
    # Grams of CO2 = score * Wh / 1,000,000
    baseline_grams = (baseline_score * wh_factor) // 1000000
    operated_grams = (operated_score * wh_factor) // 1000000
    saved_grams = (difference_score * wh_factor) // 1000000 if difference_score > 0 else 0

    min_litres = min(storage)
    max_litres = max(storage)
    water_debt = initial_litres - level if level < initial_litres else 0
    terminal_surplus = level - initial_litres if level > initial_litres else 0

    hourly_ok = not any(v.hour < 24 for v in violations)
    storage_restored = (level == initial_litres)
    carbon_positive = (difference_score > 0)
    eligible = (len(violations) == 0)

    reduction_pct = (difference_score / baseline_score * 100.0) if baseline_score > 0 else 0.0
    peak_kw = (max(plan.pumped_litres) * policy.energy_wh_per_m3) / 1000000.0
    total_kwh = (total_pumped * policy.energy_wh_per_m3) / 1000000.0

    return WaterAccountingResult(
        eligible=eligible,
        violations=violations,
        hourly_constraints_met=hourly_ok,
        starting_storage_restored=storage_restored,
        positive_carbon_difference=carbon_positive,
        baseline_score=str(baseline_score),
        operated_score=str(operated_score),
        difference_score=str(difference_score),
        baseline_co2_grams=str(baseline_grams),
        operated_co2_grams=str(operated_grams),
        saved_co2_grams=str(saved_grams),
        initial_litres=str(initial_litres),
        final_litres=str(level),
        minimum_litres=str(min_litres),
        maximum_litres=str(max_litres),
        total_pumped_litres=str(total_pumped),
        water_debt_litres=str(water_debt),
        terminal_surplus_litres=str(terminal_surplus),
        storage_trajectory_litres=[str(s) for s in storage],
        peak_hourly_kw=round(peak_kw, 2),
        total_energy_kwh=round(total_kwh, 2),
        reduction_pct=round(reduction_pct, 2)
    )
