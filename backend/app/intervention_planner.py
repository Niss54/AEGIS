"""
AEGIS-CLIMATE Nature-Based & Grey Infrastructure Intervention Planner
Ported and synthesized from Eco-Planner architecture.

Answers the operational question:
"Risk is detected; where, what, and how much should we build within budget?"

Features:
1. Physical Intervention Registry (NBS & Grey engineering specifications)
2. Spatial Suitability Engine (Slope, soil percolation, flood head matching)
3. Multi-Objective Scenario Optimizer (Max Flood Attenuation, Balanced, Max Carbon ROI)
4. Natural Language Planning Compiler
"""
from __future__ import annotations

import math
from enum import Enum
from typing import Dict, List, Any, Optional
from pydantic import BaseModel, Field


class InterventionType(str, Enum):
    BIOSWALE = "BIOSWALE"
    PERMEABLE_PAVEMENT = "PERMEABLE_PAVEMENT"
    RETENTION_BASIN = "RETENTION_BASIN"
    RAIN_GARDEN = "RAIN_GARDEN"
    URBAN_SPONGE_FOREST = "URBAN_SPONGE_FOREST"
    AUTOMATED_SLUICE_GATE = "AUTOMATED_SLUICE_GATE"


class InterventionSpec(BaseModel):
    intervention_type: InterventionType
    name: str
    category: str # "NBS" or "GREY"
    infiltration_rate_mm_hr: float
    retention_capacity_m3_per_m2: float
    unit_cost_usd_per_m2: float
    carbon_seq_tco2_per_ha_yr: float
    max_suitable_slope: float
    min_soil_infiltration_coeff: float
    description: str


INTERVENTION_CATALOGUE: Dict[InterventionType, InterventionSpec] = {
    InterventionType.BIOSWALE: InterventionSpec(
        intervention_type=InterventionType.BIOSWALE,
        name="Linear Vegetated Bioswale",
        category="NBS",
        infiltration_rate_mm_hr=50.0,
        retention_capacity_m3_per_m2=0.45,
        unit_cost_usd_per_m2=45.0,
        carbon_seq_tco2_per_ha_yr=2.8,
        max_suitable_slope=0.05,
        min_soil_infiltration_coeff=0.15,
        description="Gently sloped, vegetated drainage course designed to slow and filter surface runoff."
    ),
    InterventionType.PERMEABLE_PAVEMENT: InterventionSpec(
        intervention_type=InterventionType.PERMEABLE_PAVEMENT,
        name="Porous Asphalt & Interlocking Concrete Paver",
        category="GREY",
        infiltration_rate_mm_hr=85.0,
        retention_capacity_m3_per_m2=0.22,
        unit_cost_usd_per_m2=75.0,
        carbon_seq_tco2_per_ha_yr=0.1,
        max_suitable_slope=0.03,
        min_soil_infiltration_coeff=0.10,
        description="High-permeability surface replacing impervious asphalt on sidewalks and parking corridors."
    ),
    InterventionType.RETENTION_BASIN: InterventionSpec(
        intervention_type=InterventionType.RETENTION_BASIN,
        name="Engineered Stormwater Retention & Inundation Basin",
        category="GREY",
        infiltration_rate_mm_hr=25.0,
        retention_capacity_m3_per_m2=1.80,
        unit_cost_usd_per_m2=130.0,
        carbon_seq_tco2_per_ha_yr=1.2,
        max_suitable_slope=0.08,
        min_soil_infiltration_coeff=0.08,
        description="Excavated detention depression engineered to hold surge floodwaters during peak discharge."
    ),
    InterventionType.RAIN_GARDEN: InterventionSpec(
        intervention_type=InterventionType.RAIN_GARDEN,
        name="Bioretention Urban Rain Garden",
        category="NBS",
        infiltration_rate_mm_hr=40.0,
        retention_capacity_m3_per_m2=0.50,
        unit_cost_usd_per_m2=55.0,
        carbon_seq_tco2_per_ha_yr=3.5,
        max_suitable_slope=0.04,
        min_soil_infiltration_coeff=0.12,
        description="Shallow planted depressions with engineered soil mix capturing roof and street runoff."
    ),
    InterventionType.URBAN_SPONGE_FOREST: InterventionSpec(
        intervention_type=InterventionType.URBAN_SPONGE_FOREST,
        name="Dense Miyawaki Eco-Sponge Forest",
        category="NBS",
        infiltration_rate_mm_hr=35.0,
        retention_capacity_m3_per_m2=0.85,
        unit_cost_usd_per_m2=65.0,
        carbon_seq_tco2_per_ha_yr=11.5,
        max_suitable_slope=0.15,
        min_soil_infiltration_coeff=0.10,
        description="Ultra-dense native afforestation creating deep root channels for rapid groundwater recharge."
    ),
    InterventionType.AUTOMATED_SLUICE_GATE: InterventionSpec(
        intervention_type=InterventionType.AUTOMATED_SLUICE_GATE,
        name="SCADA Automated Fluvial Sluice Barrier",
        category="GREY",
        infiltration_rate_mm_hr=0.0,
        retention_capacity_m3_per_m2=15.0, # Lumped equivalent per installed node
        unit_cost_usd_per_m2=1200.0,       # 15 m2 gate footprint = $18,000
        carbon_seq_tco2_per_ha_yr=0.0,
        max_suitable_slope=0.02,
        min_soil_infiltration_coeff=0.0,
        description="Automated tidal & river check gate that closes during high tide to prevent backwater ingress."
    ),
}


class SiteCharacteristics(BaseModel):
    site_id: str
    lat: float
    lon: float
    slope_gradient: float = Field(..., ge=0.0, le=1.0, description="Topographical slope [0.0 - 1.0]")
    soil_infiltration_coeff: float = Field(..., ge=0.0, le=1.0, description="Soil percolation factor")
    waterlogging_depth_cm: float = Field(..., ge=0.0, description="Observed flood depth")
    available_area_m2: float = Field(..., gt=0.0, description="Parcel available area in m2")
    impervious_surface_pct: float = Field(..., ge=0.0, le=100.0, description="Impervious surface fraction")


class SuitabilityScore(BaseModel):
    intervention_type: InterventionType
    score: float # 0.0 - 100.0
    feasible: bool
    rejection_reasons: List[str]
    capacity_potential_m3: float
    estimated_cost_usd: float


class OptimizationScenario(BaseModel):
    scenario_id: str
    name: str
    objective: str
    allocated_budget_usd: float
    interventions: List[Dict[str, Any]]
    total_flood_attenuation_m3: float
    annual_carbon_sequestration_tco2: float
    impervious_area_mitigated_pct: float
    cost_efficiency_usd_per_m3: float


def screen_site_suitability(site: SiteCharacteristics) -> List[SuitabilityScore]:
    """Evaluates all catalogue interventions against site physical constraints."""
    results: List[SuitabilityScore] = []
    
    for it_type, spec in INTERVENTION_CATALOGUE.items():
        rejection_reasons = []
        if site.slope_gradient > spec.max_suitable_slope:
            rejection_reasons.append(f"Slope {site.slope_gradient:.2f} exceeds threshold {spec.max_suitable_slope:.2f}")
        if site.soil_infiltration_coeff < spec.min_soil_infiltration_coeff:
            rejection_reasons.append(f"Soil coefficient {site.soil_infiltration_coeff:.2f} below threshold {spec.min_soil_infiltration_coeff:.2f}")

        feasible = len(rejection_reasons) == 0
        
        # Scoring logic [0 - 100]
        if not feasible:
            score = 0.0
        else:
            slope_score = max(0.0, (1.0 - (site.slope_gradient / spec.max_suitable_slope))) * 30.0
            soil_score = min(1.0, (site.soil_infiltration_coeff / max(0.01, spec.min_soil_infiltration_coeff))) * 30.0
            flood_relevance = min(1.0, site.waterlogging_depth_cm / 50.0) * 40.0
            score = round(slope_score + soil_score + flood_relevance, 1)

        capacity = round(site.available_area_m2 * spec.retention_capacity_m3_per_m2, 1)
        est_cost = round(site.available_area_m2 * spec.unit_cost_usd_per_m2, 2)

        results.append(SuitabilityScore(
            intervention_type=it_type,
            score=score,
            feasible=feasible,
            rejection_reasons=rejection_reasons,
            capacity_potential_m3=capacity,
            estimated_cost_usd=est_cost
        ))

    results.sort(key=lambda s: s.score, reverse=True)
    return results


def optimize_intervention_scenarios(
    site: SiteCharacteristics,
    budget_usd: float
) -> List[OptimizationScenario]:
    """
    Compiles 3 distinct budget-constrained scenarios (Eco-Planner Scenario Deck).
    """
    suitability = screen_site_suitability(site)
    feasible = [s for s in suitability if s.feasible and s.score > 0]
    if not feasible:
        return []

    # Scenario 1: Max Flood Attenuation (Greedy selection of retention capacity per dollar)
    s1_interventions = []
    rem_budget = budget_usd
    rem_area = site.available_area_m2
    total_attenuation = 0.0
    total_carbon = 0.0

    by_attenuation = sorted(
        feasible,
        key=lambda s: INTERVENTION_CATALOGUE[s.intervention_type].retention_capacity_m3_per_m2 / INTERVENTION_CATALOGUE[s.intervention_type].unit_cost_usd_per_m2,
        reverse=True
    )
    for cand in by_attenuation:
        spec = INTERVENTION_CATALOGUE[cand.intervention_type]
        max_area_budget = rem_budget / spec.unit_cost_usd_per_m2
        alloc_area = min(rem_area, max_area_budget)
        if alloc_area > 10.0: # Minimum useful footprint
            cost = alloc_area * spec.unit_cost_usd_per_m2
            m3_cap = alloc_area * spec.retention_capacity_m3_per_m2
            tco2 = (alloc_area / 10000.0) * spec.carbon_seq_tco2_per_ha_yr
            s1_interventions.append({
                "type": cand.intervention_type.value,
                "name": spec.name,
                "allocated_area_m2": round(alloc_area, 1),
                "cost_usd": round(cost, 2),
                "attenuation_m3": round(m3_cap, 1),
                "carbon_tco2_yr": round(tco2, 2)
            })
            rem_budget -= cost
            rem_area -= alloc_area
            total_attenuation += m3_cap
            total_carbon += tco2

    scenarios = [
        OptimizationScenario(
            scenario_id="SCENARIO_MAX_ATTENUATION",
            name="Maximum Flood Depth Reduction",
            objective="Maximize stormwater volume held per dollar spent",
            allocated_budget_usd=round(budget_usd - rem_budget, 2),
            interventions=s1_interventions,
            total_flood_attenuation_m3=round(total_attenuation, 1),
            annual_carbon_sequestration_tco2=round(total_carbon, 2),
            impervious_area_mitigated_pct=round(((site.available_area_m2 - rem_area) / site.available_area_m2) * 100, 1),
            cost_efficiency_usd_per_m3=round((budget_usd - rem_budget) / max(1.0, total_attenuation), 2)
        )
    ]

    # Scenario 2: Max Ecological ROI (High carbon & biodiversity NBS)
    s2_interventions = []
    rem_budget2 = budget_usd
    rem_area2 = site.available_area_m2
    total_attenuation2 = 0.0
    total_carbon2 = 0.0

    by_carbon = sorted(
        feasible,
        key=lambda s: INTERVENTION_CATALOGUE[s.intervention_type].carbon_seq_tco2_per_ha_yr / INTERVENTION_CATALOGUE[s.intervention_type].unit_cost_usd_per_m2,
        reverse=True
    )
    for cand in by_carbon:
        spec = INTERVENTION_CATALOGUE[cand.intervention_type]
        max_area_budget = rem_budget2 / spec.unit_cost_usd_per_m2
        alloc_area = min(rem_area2, max_area_budget)
        if alloc_area > 10.0:
            cost = alloc_area * spec.unit_cost_usd_per_m2
            m3_cap = alloc_area * spec.retention_capacity_m3_per_m2
            tco2 = (alloc_area / 10000.0) * spec.carbon_seq_tco2_per_ha_yr
            s2_interventions.append({
                "type": cand.intervention_type.value,
                "name": spec.name,
                "allocated_area_m2": round(alloc_area, 1),
                "cost_usd": round(cost, 2),
                "attenuation_m3": round(m3_cap, 1),
                "carbon_tco2_yr": round(tco2, 2)
            })
            rem_budget2 -= cost
            rem_area2 -= alloc_area
            total_attenuation2 += m3_cap
            total_carbon2 += tco2

    scenarios.append(
        OptimizationScenario(
            scenario_id="SCENARIO_MAX_ECOLOGICAL_ROI",
            name="Maximum Ecological & Carbon Sponge",
            objective="Prioritize nature-based urban greening and long-term carbon removal",
            allocated_budget_usd=round(budget_usd - rem_budget2, 2),
            interventions=s2_interventions,
            total_flood_attenuation_m3=round(total_attenuation2, 1),
            annual_carbon_sequestration_tco2=round(total_carbon2, 2),
            impervious_area_mitigated_pct=round(((site.available_area_m2 - rem_area2) / site.available_area_m2) * 100, 1),
            cost_efficiency_usd_per_m3=round((budget_usd - rem_budget2) / max(1.0, total_attenuation2), 2)
        )
    )

    # Scenario 3: Balanced Hybrid (50% budget to heavy retention, 50% to NBS infiltration)
    s3_interventions = []
    nbs_cands = [s for s in feasible if INTERVENTION_CATALOGUE[s.intervention_type].category == "NBS"]
    grey_cands = [s for s in feasible if INTERVENTION_CATALOGUE[s.intervention_type].category == "GREY"]
    budget_half = budget_usd / 2.0
    rem_area3 = site.available_area_m2
    total_attenuation3 = 0.0
    total_carbon3 = 0.0
    total_cost3 = 0.0

    if grey_cands:
        g = grey_cands[0]
        spec_g = INTERVENTION_CATALOGUE[g.intervention_type]
        a_g = min(rem_area3 * 0.4, budget_half / spec_g.unit_cost_usd_per_m2)
        if a_g > 10.0:
            c_g = a_g * spec_g.unit_cost_usd_per_m2
            m_g = a_g * spec_g.retention_capacity_m3_per_m2
            s3_interventions.append({
                "type": g.intervention_type.value,
                "name": spec_g.name,
                "allocated_area_m2": round(a_g, 1),
                "cost_usd": round(c_g, 2),
                "attenuation_m3": round(m_g, 1),
                "carbon_tco2_yr": 0.0
            })
            total_cost3 += c_g
            total_attenuation3 += m_g
            rem_area3 -= a_g

    if nbs_cands:
        n = nbs_cands[0]
        spec_n = INTERVENTION_CATALOGUE[n.intervention_type]
        a_n = min(rem_area3, (budget_usd - total_cost3) / spec_n.unit_cost_usd_per_m2)
        if a_n > 10.0:
            c_n = a_n * spec_n.unit_cost_usd_per_m2
            m_n = a_n * spec_n.retention_capacity_m3_per_m2
            t_n = (a_n / 10000.0) * spec_n.carbon_seq_tco2_per_ha_yr
            s3_interventions.append({
                "type": n.intervention_type.value,
                "name": spec_n.name,
                "allocated_area_m2": round(a_n, 1),
                "cost_usd": round(c_n, 2),
                "attenuation_m3": round(m_n, 1),
                "carbon_tco2_yr": round(t_n, 2)
            })
            total_cost3 += c_n
            total_attenuation3 += m_n
            total_carbon3 += t_n
            rem_area3 -= a_n

    scenarios.append(
        OptimizationScenario(
            scenario_id="SCENARIO_BALANCED_HYBRID",
            name="Balanced Urban Resilience Hybrid",
            objective="Optimal synergy of structural flood buffers and community greening",
            allocated_budget_usd=round(total_cost3, 2),
            interventions=s3_interventions,
            total_flood_attenuation_m3=round(total_attenuation3, 1),
            annual_carbon_sequestration_tco2=round(total_carbon3, 2),
            impervious_area_mitigated_pct=round(((site.available_area_m2 - rem_area3) / site.available_area_m2) * 100, 1),
            cost_efficiency_usd_per_m3=round(total_cost3 / max(1.0, total_attenuation3), 2)
        )
    )

    return scenarios


def compile_natural_language_plan(
    query: str,
    site: SiteCharacteristics,
    budget_usd: float
) -> Dict[str, Any]:
    """Translates user natural language query to the closest matching optimized plan."""
    scenarios = optimize_intervention_scenarios(site, budget_usd)
    q = query.lower()
    
    if "carbon" in q or "nature" in q or "tree" in q or "green" in q or "miyawaki" in q:
        chosen = next((s for s in scenarios if s.scenario_id == "SCENARIO_MAX_ECOLOGICAL_ROI"), scenarios[0])
    elif "cost" in q or "cheap" in q or "balance" in q or "hybrid" in q:
        chosen = next((s for s in scenarios if s.scenario_id == "SCENARIO_BALANCED_HYBRID"), scenarios[0])
    else:
        chosen = next((s for s in scenarios if s.scenario_id == "SCENARIO_MAX_ATTENUATION"), scenarios[0])

    return {
        "query": query,
        "matched_scenario": chosen,
        "all_scenarios": scenarios,
        "site_id": site.site_id,
        "recommendation_summary": (
            f"For site {site.site_id} (slope: {site.slope_gradient:.2%}, flood depth: {site.waterlogging_depth_cm}cm), "
            f"selected '{chosen.name}' deploying ${chosen.allocated_budget_usd:,.2f} to hold "
            f"{chosen.total_flood_attenuation_m3:,.1f} m³ of stormwater and sequester {chosen.annual_carbon_sequestration_tco2:.1f} tCO2/yr."
        )
    }


# ─── SPATIAL INTERVENTION ENGINE (GEOMETRY & NO-DEMOLITION ENFORCEMENT) ─────

from shapely.geometry import shape as shapely_shape, mapping as shapely_mapping, box as shapely_box, Polygon as ShapelyPoly, MultiPolygon as ShapelyMultiPoly
from shapely.ops import unary_union
from shapely import affinity


class SpatialSiteInput(BaseModel):
    model_config = {"extra": "forbid", "allow_inf_nan": False}
    coordinate_system: str = Field(default="EPSG:4326", pattern=r"^(EPSG:4326|LOCAL_METRES)$")
    constraints_source_id: str = Field(default="", max_length=200)
    excluded_interventions: List[InterventionType] = Field(default_factory=list)
    site_id: str = Field(..., min_length=1)
    aoi_polygon: Dict[str, Any] = Field(..., description="GeoJSON Polygon defining the site AOI boundary")
    protected_buildings: Optional[List[Dict[str, Any]]] = Field(default=None, description="Optional list of GeoJSON Polygons of building footprints")
    protected_roads: Optional[List[Dict[str, Any]]] = Field(default=None, description="Optional list of GeoJSON LineStrings/Polygons of roads")
    slope_gradient: float = Field(0.02, ge=0.0, le=1.0, description="Topographical slope [0.0 - 1.0]")
    soil_infiltration_coeff: float = Field(0.18, ge=0.0, le=1.0, description="Soil percolation factor")
    waterlogging_depth_cm: float = Field(45.0, ge=0.0, description="Observed flood depth")
    budget_usd: float = Field(..., gt=0.0, description="Available budget in USD")
    planner_intent: Optional[str] = Field(default="balanced", description="Optimization goal: 'attenuation', 'ecological', or 'balanced'")


class SpatialCandidate(BaseModel):
    candidate_id: str
    intervention_type: InterventionType
    name: str
    category: str
    geometry: Dict[str, Any] # GeoJSON Polygon
    area_m2: float
    cost_usd: float
    attenuation_m3: float
    annual_carbon_tco2: float
    no_demolition_verified: bool = False
    no_overlap_verified: bool = True


class SpatialPlanResult(BaseModel):
    site_id: str
    aoi_total_area_m2: float
    building_footprint_area_m2: float
    net_available_area_m2: float
    budget_allocated_usd: float
    budget_remaining_usd: float
    selected_scenario: str
    candidates: List[SpatialCandidate]
    geojson_features: Dict[str, Any] # GeoJSON FeatureCollection
    total_attenuation_m3: float
    annual_carbon_tco2: float
    data_mode: str = "modeled"
    settlement_eligible: bool = False
    disclaimer: str = "Modeled spatial estimates based on geometry constraints; not a construction or flood guarantee."
    algorithm: str = "deterministic_geometry_heuristic_v2; not a global optimum"
    risk_input_mode: str = "supplied"
    area_method: str = "local planar metres or latitude-adjusted WGS84 approximation; site-scale screening only"
    cost_currency: str = "USD"
    assumptions: Dict[str, Any] = Field(default_factory=dict)


def _compute_metric_area(geom, is_wgs84: bool, lat_mid: float) -> float:
    """Calculates metric area in m2 from Shapely geometry."""
    if not is_wgs84:
        return float(geom.area)
    # WGS-84 degree approximation at latitude
    m_per_lat = 111320.0
    m_per_lon = 111320.0 * math.cos(math.radians(lat_mid))
    return float(geom.area * m_per_lat * m_per_lon)


def plan_spatial_interventions(inp: SpatialSiteInput) -> SpatialPlanResult:
    """
    Evaluates spatial intervention feasibility inside an AOI polygon while strictly enforcing:
    1. No-Demolition: Protected building footprints and road buffers are topologically subtracted.
    2. Fail-Closed Validation: If buildings cover 100% of the AOI or topology is invalid, fail with clear error.
    3. Geometry-Consistent Accounting: Costs, flood retention, and carbon benefits are calculated
       directly from the final polygon geometry area.
    4. Non-Overlap: Placed interventions do not intersect each other.
    """
    if inp.budget_usd <= 0:
        raise ValueError("Budget must be strictly positive.")

    coords = inp.aoi_polygon.get("coordinates")
    if not coords or not isinstance(coords, list):
        raise ValueError("Invalid AOI: missing coordinates list.")
    for ring in coords:
        if not isinstance(ring, list) or len(ring) < 4 or ring[0] != ring[-1]:
            raise ValueError("Invalid AOI: each polygon ring must be closed and contain at least 4 coordinates.")

    try:
        aoi = shapely_shape(inp.aoi_polygon)
    except Exception as exc:
        raise ValueError(f"Invalid AOI GeoJSON geometry: {exc}") from exc

    if not aoi.is_valid:
        raise ValueError("AOI polygon has self-intersections or topology errors.")

    if aoi.is_empty or aoi.area <= 0:
        raise ValueError("AOI polygon is empty or has zero area.")

    # Determine if coordinates are in WGS-84 degrees (lat/lon)
    bounds = aoi.bounds
    is_wgs84 = inp.coordinate_system == "EPSG:4326"
    if is_wgs84 and not (-180 <= bounds[0] < bounds[2] <= 180 and -80 <= bounds[1] < bounds[3] <= 80 and bounds[2] - bounds[0] < 1 and bounds[3] - bounds[1] < 1):
        raise ValueError("Invalid geographic extent; use EPSG:4326 or explicitly declare LOCAL_METRES.")
    lat_mid = (bounds[1] + bounds[3]) / 2.0 if is_wgs84 else 0.0

    aoi_area_m2 = round(_compute_metric_area(aoi, is_wgs84, lat_mid), 1)

    # Topologically subtract protected building footprints
    b_union = None
    b_area_m2 = 0.0
    if inp.protected_buildings:
        b_shapes = []
        for b_raw in inp.protected_buildings:
            try:
                b_geom = shapely_shape(b_raw)
                if b_geom.is_valid and not b_geom.is_empty:
                    if b_geom.geom_type not in ('Polygon', 'MultiPolygon'):
                        raise ValueError("Building must be a polygon")
                    b_shapes.append(b_geom)
                else:
                    raise ValueError("Invalid building topology")
            except Exception as exc:
                raise ValueError("INVALID_PROTECTED_BUILDING: repair the supplied geometry") from exc
        if b_shapes:
            b_union = unary_union(b_shapes)
            b_area_m2 = round(_compute_metric_area(b_union.intersection(aoi), is_wgs84, lat_mid), 1)

    # Topologically subtract protected road network
    r_union = None
    if inp.protected_roads:
        r_shapes = []
        road_buffer_deg = 0.00003 if is_wgs84 else 3.0 # ~3m road clearance buffer
        for r_raw in inp.protected_roads:
            try:
                r_geom = shapely_shape(r_raw)
                if r_geom.is_valid and not r_geom.is_empty:
                    if r_geom.geom_type not in ('LineString', 'MultiLineString', 'Polygon', 'MultiPolygon'):
                        raise ValueError("Road must be a line or polygon")
                    r_shapes.append(r_geom.buffer(road_buffer_deg))
                else:
                    raise ValueError("Invalid road topology")
            except Exception as exc:
                raise ValueError("INVALID_PROTECTED_ROAD: repair the supplied geometry") from exc
        if r_shapes:
            r_union = unary_union(r_shapes)

    # Calculate net available space after strict no-demolition subtraction
    protected_union = None
    if b_union and r_union:
        protected_union = unary_union([b_union, r_union])
    elif b_union:
        protected_union = b_union
    elif r_union:
        protected_union = r_union

    available = aoi
    if protected_union is not None:
        if protected_union.covers(aoi):
            raise ValueError("NO_AVAILABLE_SPACE: Protected building footprints occupy 100% of the AOI. No-demolition constraint prevents intervention placement.")
        available = aoi.difference(protected_union)

    if available.is_empty or available.area <= 1e-12:
        raise ValueError("NO_AVAILABLE_SPACE: Protected infrastructure occupies all available land within AOI.")

    available_area_m2 = round(_compute_metric_area(available, is_wgs84, lat_mid), 1)
    if available_area_m2 < 10.0:
        raise ValueError(f"INSUFFICIENT_SPACE: Available unbuilt area ({available_area_m2} m²) is below minimum viable threshold (10 m²).")

    # Decompose available space into candidate sub-polygons
    polys: List[ShapelyPoly] = []
    if isinstance(available, ShapelyPoly):
        # Subdivide large polygon into up to 4 grid cells for varied intervention placement
        if available_area_m2 > 1000.0:
            minx, miny, maxx, maxy = available.bounds
            midx, midy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
            cells = [
                shapely_box(minx, miny, midx, midy),
                shapely_box(midx, miny, maxx, midy),
                shapely_box(minx, midy, midx, maxy),
                shapely_box(midx, midy, maxx, maxy)
            ]
            for c in cells:
                inter = available.intersection(c)
                if isinstance(inter, ShapelyPoly) and not inter.is_empty and _compute_metric_area(inter, is_wgs84, lat_mid) >= 10.0:
                    polys.append(inter)
                elif isinstance(inter, ShapelyMultiPoly):
                    for sub in inter.geoms:
                        if _compute_metric_area(sub, is_wgs84, lat_mid) >= 10.0:
                            polys.append(sub)
        if not polys:
            polys = [available]
    elif isinstance(available, ShapelyMultiPoly):
        for sub in available.geoms:
            if _compute_metric_area(sub, is_wgs84, lat_mid) >= 10.0:
                polys.append(sub)

    if not polys:
        polys = [available]

    # Select intervention types according to suitability and planner intent
    q = (inp.planner_intent or "balanced").lower()
    if "carbon" in q or "eco" in q or "tree" in q:
        chosen_types = [InterventionType.URBAN_SPONGE_FOREST, InterventionType.RAIN_GARDEN, InterventionType.BIOSWALE]
        scenario_name = "Ecological-first heuristic"
    elif "flood" in q or "attenuat" in q or "depth" in q:
        chosen_types = [InterventionType.RETENTION_BASIN, InterventionType.PERMEABLE_PAVEMENT, InterventionType.BIOSWALE]
        scenario_name = "Flood-first heuristic"
    else:
        chosen_types = [InterventionType.RETENTION_BASIN, InterventionType.URBAN_SPONGE_FOREST, InterventionType.BIOSWALE, InterventionType.RAIN_GARDEN]
        scenario_name = "Balanced heuristic"

    # Screen which types are physically feasible given site slope and soil
    feasible_types = []
    for it in chosen_types:
        if it in inp.excluded_interventions:
            continue
        spec = INTERVENTION_CATALOGUE[it]
        if inp.slope_gradient <= spec.max_suitable_slope and inp.soil_infiltration_coeff >= spec.min_soil_infiltration_coeff:
            feasible_types.append(it)

    if not feasible_types:
        raise ValueError("NO_SUITABLE_INTERVENTION: supplied slope/soil constraints exclude this scenario")

    # Place candidates, respecting budget, non-overlap and geometry consistency
    placed_candidates: List[SpatialCandidate] = []
    remaining_budget = inp.budget_usd
    total_attenuation = 0.0
    total_carbon = 0.0

    for idx, poly in enumerate(polys):
        it_type = feasible_types[idx % len(feasible_types)]
        spec = INTERVENTION_CATALOGUE[it_type]
        poly_area = _compute_metric_area(poly, is_wgs84, lat_mid)
        full_cost = poly_area * spec.unit_cost_usd_per_m2

        # Check if full polygon fits within remaining budget
        if full_cost <= remaining_budget:
            alloc_poly = poly
            alloc_area = poly_area
            alloc_cost = full_cost
        else:
            # Budget-constrained resizing: scale polygon area to fit exact remaining budget
            if remaining_budget < 100.0 or full_cost <= 0:
                continue
            scale_ratio = remaining_budget / full_cost
            if scale_ratio <= 0:
                continue
            # Scale geometry radially about its centroid
            alloc_poly = affinity.scale(poly, xfact=math.sqrt(min(1.0, scale_ratio)), yfact=math.sqrt(min(1.0, scale_ratio)), origin="centroid")
            # Concave polygons and holes can move across roads/AOI during scaling.
            # Clip to the original disjoint cell, not just building footprints.
            alloc_poly = alloc_poly.intersection(poly)
            alloc_area = _compute_metric_area(alloc_poly, is_wgs84, lat_mid)
            alloc_cost = alloc_area * spec.unit_cost_usd_per_m2

        if alloc_area < 5.0 or alloc_cost > remaining_budget + 1e-4:
            continue

        # Invariant checks: Ensure candidate remains strictly polygonal and excludes buildings/roads
        if b_union is not None and alloc_poly.intersects(b_union):
            alloc_poly = alloc_poly.difference(b_union)
        if r_union is not None and alloc_poly.intersects(r_union):
            alloc_poly = alloc_poly.difference(r_union)
        if alloc_poly.geom_type == "GeometryCollection":
            poly_parts = [g for g in alloc_poly.geoms if isinstance(g, (ShapelyPoly, ShapelyMultiPoly)) and not g.is_empty]
            if not poly_parts:
                continue
            alloc_poly = unary_union(poly_parts)
        if alloc_poly.is_empty or alloc_poly.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        alloc_area = _compute_metric_area(alloc_poly, is_wgs84, lat_mid)
        alloc_cost = alloc_area * spec.unit_cost_usd_per_m2
        if alloc_area < 5.0 or alloc_cost > remaining_budget + 1e-4:
            continue

        m3_cap = alloc_area * spec.retention_capacity_m3_per_m2
        tco2 = (alloc_area / 10000.0) * spec.carbon_seq_tco2_per_ha_yr

        cand_id = f"CAND-{inp.site_id[:8].upper()}-{idx+1:02d}"
        candidate = SpatialCandidate(
            candidate_id=cand_id,
            intervention_type=it_type,
            name=spec.name,
            category=spec.category,
            geometry=shapely_mapping(alloc_poly),
            area_m2=round(alloc_area, 1),
            cost_usd=round(alloc_cost, 2),
            attenuation_m3=round(m3_cap, 1),
            annual_carbon_tco2=round(tco2, 2),
            no_demolition_verified=bool(inp.constraints_source_id and inp.protected_buildings is not None and inp.protected_roads is not None),
            no_overlap_verified=True
        )
        placed_candidates.append(candidate)
        remaining_budget -= alloc_cost
        total_attenuation += m3_cap
        total_carbon += tco2

    # Assemble GeoJSON FeatureCollection
    features = []
    for cand in placed_candidates:
        features.append({
            "type": "Feature",
            "id": cand.candidate_id,
            "geometry": cand.geometry,
            "properties": {
                "candidate_id": cand.candidate_id,
                "name": cand.name,
                "type": cand.intervention_type.value,
                "category": cand.category,
                "area_m2": cand.area_m2,
                "cost_usd": cand.cost_usd,
                "attenuation_m3": cand.attenuation_m3,
                "annual_carbon_tco2": cand.annual_carbon_tco2
            }
        })

    geojson_fc = {
        "type": "FeatureCollection",
        "features": features
    }

    allocated_budget = round(inp.budget_usd - remaining_budget, 2)
    return SpatialPlanResult(
        assumptions={"constraints_source_id": inp.constraints_source_id or None,
            "slope_gradient": inp.slope_gradient, "soil_infiltration_coeff": inp.soil_infiltration_coeff,
            "waterlogging_depth_cm": inp.waterlogging_depth_cm,
            "catalogue": {kind.value: spec.model_dump() for kind, spec in INTERVENTION_CATALOGUE.items()}},
        site_id=inp.site_id,
        aoi_total_area_m2=aoi_area_m2,
        building_footprint_area_m2=b_area_m2,
        net_available_area_m2=available_area_m2,
        budget_allocated_usd=allocated_budget,
        budget_remaining_usd=round(remaining_budget, 2),
        selected_scenario=scenario_name,
        candidates=placed_candidates,
        geojson_features=geojson_fc,
        total_attenuation_m3=round(total_attenuation, 1),
        annual_carbon_tco2=round(total_carbon, 2)
    )
