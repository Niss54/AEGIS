"""Compare pump schedules on identical loads using the production accounting engine."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from backend.app.constrained_water_accounting import HourlyWaterPlan, WaterPolicy, evaluate_water_plan


# JSON numbers must round-trip exactly through JavaScript MCP clients.
Quantity = Annotated[StrictInt, Field(ge=-(2**53 - 1), le=2**53 - 1)]
Hours = Annotated[list[Quantity], Field(min_length=24, max_length=24)]


class PumpSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    pumped_litres: Hours


class CompareWaterPlans(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    demand_litres: Hours
    grid_intensity_gco2_kwh: Hours
    schedules: list[PumpSchedule] = Field(min_length=2, max_length=8)
    policy: WaterPolicy = Field(default_factory=WaterPolicy)

    @field_validator("policy", mode="before")
    @classmethod
    def parse_policy(cls, value):
        if not isinstance(value, dict):
            raise ValueError("policy must be an object")
        try:
            return WaterPolicy(**value)
        except TypeError as exc:
            raise ValueError("Unexpected water policy field") from exc

    @model_validator(mode="after")
    def unique_names(self):
        names = [s.name.strip().casefold() for s in self.schedules]
        if len(names) != len(set(names)):
            raise ValueError("Schedule names must be distinct")
        return self


def compare_water_plans(arguments: dict) -> dict:
    request = CompareWaterPlans.model_validate(arguments)
    comparisons = []
    best_score = None
    recommended = []
    for schedule in request.schedules:
        result = evaluate_water_plan(HourlyWaterPlan(
            demand_litres=request.demand_litres, pumped_litres=schedule.pumped_litres,
            grid_intensity_gco2_kwh=request.grid_intensity_gco2_kwh,
        ), request.policy)
        comparisons.append({
            "name": schedule.name, "eligible": result.eligible,
            "baseline_co2_grams": result.baseline_co2_grams, "operated_co2_grams": result.operated_co2_grams,
            "admissible_savings_grams": result.saved_co2_grams if result.eligible else None,
            "difference_score": result.difference_score,
            "water_debt_litres": result.water_debt_litres,
            "minimum_storage_litres": result.minimum_litres, "final_storage_litres": result.final_litres,
            "first_violation": result.violations[0].model_dump() if result.violations else None,
            "violation_codes": list(dict.fromkeys(v.code for v in result.violations)),
        })
        if result.eligible:
            score = int(result.difference_score)
            if best_score is None or score > best_score:
                best_score, recommended = score, [schedule.name]
            elif score == best_score:
                recommended.append(schedule.name)
    return {
        "data_mode": "supplied", "method_version": result.method_version, "scope": result.scope,
        "settlement_eligible": False, "recommended": recommended, "schedules": comparisons,
    }
