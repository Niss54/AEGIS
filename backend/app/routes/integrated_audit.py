"""
AEGIS-CLIMATE Integrated Multi-Project Verification & Planning REST Router
Unifies verifiable verification and planning patterns across five environmental modules:
- Proof of Forest (Satellite verification)
- Tomorrow's Reserve (Constrained water & carbon accounting)
- Eco-Planner (Spatial intervention suitability & budget scenario optimization)
- Ingot (Traceable calculation DAGs, selective disclosure & duplicate prevention)
- EmbedProof (Uncertainty-aware screening, reviewer sign-offs & portable evidence bundles)
"""
from typing import Dict, List, Any, Optional
from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel, Field
from datetime import date
from dataclasses import asdict
from backend.app.verification_contract import (
    ClaimScope,
    SourceProvenance,
    VerificationLifecycle,
    envelope,
    check_envelope
)

from backend.app.constrained_water_accounting import (
    HourlyWaterPlan,
    WaterPolicy,
    evaluate_water_plan,
    WaterAccountingResult
)
from backend.app.intervention_planner import (
    SiteCharacteristics,
    screen_site_suitability,
    optimize_intervention_scenarios,
    compile_natural_language_plan,
    plan_spatial_interventions,
    SpatialSiteInput,
    SpatialPlanResult,
    SuitabilityScore,
    OptimizationScenario
)
from backend.app.traceable_accounting import (
    TraceableCalculationDAG,
    CalculationInput,
    EvidenceProvenance,
    SelectiveDisclosureEngine,
    DuplicateClaimRegistry
)
from backend.app.evidence_bundle import (
    EmbedProofEngine,
    UncertaintyScreeningResult,
    PortableEvidenceBundle
)

router = APIRouter(prefix="/integrated", tags=["Integrated Climate Intelligence & Audit Engine"])
from backend.app.evidence_store import runtime_path, require_reviewer, trusted_keys
global_duplicate_registry = DuplicateClaimRegistry(runtime_path('claims.sqlite3'))


# ─── 1. TOMORROW'S RESERVE: CONSTRAINED ACCOUNTING ───────────────────────────

class WaterEvaluateRequest(BaseModel):
    plan: HourlyWaterPlan
    initial_m3: Optional[float] = 12000.0
    reserve_m3: Optional[float] = 5000.0
    capacity_m3: Optional[float] = 24000.0
    pump_max_m3: Optional[float] = 6000.0
    energy_wh_per_m3: Optional[float] = 350.0


@router.post("/water-accounting/evaluate", response_model=WaterAccountingResult)
def evaluate_water_accounting(req: WaterEvaluateRequest):
    """
    Evaluates 24-hour pumping plan against physical conservation laws.
    Rejects water debt, pump breaches, tank overflow, and cosmetic carbon claims.
    """
    try:
        policy = WaterPolicy(**req.model_dump(exclude={"plan"}))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return evaluate_water_plan(req.plan, policy)


class WaterReportRequest(WaterEvaluateRequest):
    asset_id: str = Field(min_length=1, max_length=100)
    operating_day: date
    source_id: str = Field(min_length=1, max_length=200)


def water_document(req: WaterReportRequest, schema_version='aegis-evidence-2'):
    policy = WaterPolicy(**req.model_dump(exclude={"plan", "asset_id", "operating_day", "source_id"}))
    result = evaluate_water_plan(req.plan, policy)
    scope = ClaimScope(asset_id=req.asset_id, period_start=req.operating_day, period_end=req.operating_day,
                       claim_type="water_pumping_accounting", units="litres;gCO2")
    return envelope(scope, {"inputs": {"plan": req.plan.model_dump(), "policy": asdict(policy),
                                      "source_id": req.source_id}, "result": result.model_dump()},
                    method="aegis-water-accounting-v1", data_mode="supplied", schema_version=schema_version)


@router.post("/water-accounting/report")
def export_water_report(req: WaterReportRequest):
    try:
        return water_document(req)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/water-accounting/replay")
def replay_water_report(document: dict):
    if not check_envelope(document):
        return {"integrity_valid": False, "reproduced": False}
    try:
        scope, inputs = document["scope"], document["payload"]["inputs"]
        req = WaterReportRequest(asset_id=scope["asset_id"], operating_day=scope["period_start"],
                                 source_id=inputs["source_id"], plan=inputs["plan"], **inputs["policy"])
        expected = water_document(req, schema_version=document['schema_version'])
        return {"integrity_valid": True, "reproduced": expected == document,
                "settlement_eligible": False, "scope": "Replays supplied inputs; does not authenticate meters or an auditor."}
    except (ValueError, KeyError, TypeError):
        return {"integrity_valid": True, "reproduced": False}


# ─── 2. ECO-PLANNER: SPATIAL INTERVENTION & SCENARIOS ─────────────────────────

@router.post("/planning/suitability", response_model=List[SuitabilityScore])
def get_site_suitability(site: SiteCharacteristics):
    """
    Evaluates site physical attributes (slope, soil percolation, flood depth)
    against the catalogue of Nature-Based & Grey flood interventions.
    """
    return screen_site_suitability(site)


class OptimizationRequest(BaseModel):
    site: SiteCharacteristics
    budget_usd: float = Field(..., gt=0.0, description="Available project budget in USD")


@router.post("/planning/optimize", response_model=List[OptimizationScenario])
def get_budget_scenarios(req: OptimizationRequest):
    """
    Compiles 3 distinct multi-objective planning scenarios within budget:
    1. Maximum Flood Attenuation
    2. Maximum Ecological & Carbon ROI
    3. Balanced Resilience Hybrid
    """
    return optimize_intervention_scenarios(req.site, req.budget_usd)


class NaturalLanguagePlanRequest(BaseModel):
    query: str = Field(..., description="Planner intent (e.g. 'Plant trees to absorb water under $50k')")
    site: SiteCharacteristics
    budget_usd: float = Field(..., gt=0.0)


@router.post("/planning/compile-nlp")
def compile_nlp_plan(req: NaturalLanguagePlanRequest):
    """
    Translates natural-language planner prompt into a concrete spatial intervention schedule.
    """
    from backend.app.planning_intent import compile_constraints
    try:
        constraints=compile_constraints(req.query,req.budget_usd)
        if constraints.excluded_interventions:
            raise ValueError('Use planning/parse-intent and planning/spatial-plan for enforced exclusions')
        value=compile_natural_language_plan({'ecological':'carbon','balanced':'balanced','flood':'flood'}[constraints.goal],req.site,constraints.budget_usd)
        return {**value,'data_mode':'modeled','settlement_eligible':False,
                'limitations':'Legacy nonspatial catalogue estimate. Use the spatial planning workflow for protected geometry and placement validation.'}
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc


class IntentRequest(BaseModel):
    query: str = Field(min_length=1,max_length=2000)
    budget_usd: float = Field(gt=0,le=1e9)
    mode: str = Field(default="auto", pattern="^(auto|deterministic)$")


@router.post('/planning/parse-intent')
def parse_intent(req: IntentRequest):
    from backend.app.planning_intent import compile_constraints_hybrid
    try:
        return compile_constraints_hybrid(req.query,req.budget_usd,mode=req.mode)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc


class AutoFetchSiteRequest(BaseModel):
    aoi_polygon: Dict[str, Any]
    use_cache: bool = True


@router.post('/planning/auto-fetch')
def auto_fetch_osm_and_terrain(req: AutoFetchSiteRequest):
    """Fetch live OpenStreetMap Overpass buildings/roads and Open-Meteo DEM slope for an EPSG:4326 AOI."""
    from backend.app.geo_providers import fetch_live_site_constraints
    try:
        return fetch_live_site_constraints(req.aoi_polygon, use_cache=req.use_cache)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get('/conformal/models')
def list_conformal_models():
    """Inspect frozen Split-CQR models, SHA-256 checksums, and held-out test coverage metrics."""
    from backend.app.conformal_calibrator import get_verified_model
    models = []
    for name in ("conformal_hydrology_cqr_v1", "conformal_emissions_cqr_v1"):
        try:
            _, manifest = get_verified_model(name)
            models.append(manifest)
        except ValueError:
            continue
    return {"models": models, "count": len(models)}


@router.post('/conformal/hydrology')
def predict_conformal_hydrology(req: Dict[str, Any]):
    from backend.app.conformal_calibrator import CalibratedHydrologyRequest, screen_hydrology_conformal
    try:
        return screen_hydrology_conformal(CalibratedHydrologyRequest.model_validate(req))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post('/conformal/emissions')
def predict_conformal_emissions(req: Dict[str, Any]):
    from backend.app.conformal_calibrator import CalibratedEmissionsRequest, screen_emissions_conformal
    try:
        return screen_emissions_conformal(CalibratedEmissionsRequest.model_validate(req))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/planning/spatial-plan", response_model=SpatialPlanResult)
def create_spatial_intervention_plan(req: SpatialSiteInput):
    """
    Evaluates spatial intervention feasibility inside an AOI polygon while strictly enforcing:
    1. No-Demolition: Protected building footprints and road buffers are topologically subtracted.
    2. Fail-Closed Validation: If buildings cover 100% of the AOI or topology is invalid, fail with clear 422 error.
    3. Geometry-Consistent Accounting: Costs, flood retention, and carbon benefits are calculated
       directly from the final polygon geometry area.
    4. Non-Overlap: Placed interventions do not intersect each other.
    """
    try:
        return plan_spatial_interventions(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ─── 3. INGOT: TRACEABLE DAG & SELECTIVE DISCLOSURE ──────────────────────────

class SelectiveDisclosureCreateRequest(BaseModel):
    record_id: str
    fields: Dict[str, Any]


@router.post("/traceable/selective-disclosure/create")
def create_disclosure_record(req: SelectiveDisclosureCreateRequest):
    """Creates salted field commitments and returns root commitment hash."""
    rec = SelectiveDisclosureEngine.create_record(req.record_id, req.fields)
    return {
        "record_id": rec.record_id,
        "root_commitment": rec.root_commitment,
        "field_commitments": rec.field_commitments,
        "private_salts": rec.salts,
        "status": "UNREVIEWED_COMMITMENT",
        "trusted": False
    }


class VerifyDisclosureProofRequest(BaseModel):
    proof: Dict[str, Any]


@router.post("/traceable/selective-disclosure/verify")
def verify_disclosure_proof(req: VerifyDisclosureProofRequest):
    """Verifies that revealed fields match the root commitment without learning unrevealed values."""
    from backend.app.evidence_store import EvidenceStore, trusted_keys
    from backend.app.evidence_bundle import PortableEvidenceBundle, EmbedProofEngine
    from backend.app.verification_contract import digest
    integrity=False
    try:
        integrity = SelectiveDisclosureEngine.verify_disclosure(req.proof)
        document = EvidenceStore().get(req.proof['record_id'])
        attestation = PortableEvidenceBundle.model_validate(req.proof['attestation'])
        metrics = attestation.active_version.metrics
        revealed_source_match = all(
            not isinstance(details.get('value'), dict) or details['value'].get('source_sha256') == document['source_sha256']
            for details in req.proof['revealed_fields'].values()
        )
        valid = bool(integrity and document['status']=='APPROVED'
            and document.get('disclosure_attestation')==req.proof['attestation']
            and metrics['purpose']=='reviewed-document-disclosure-v1'
            and attestation.project_id==req.proof['record_id']
            and metrics['root_commitment']==req.proof['root_commitment']
            and metrics['source_sha256']==document['source_sha256']
            and metrics.get('reviewed_records_digest')==digest(document['records'])
            and revealed_source_match
            and EmbedProofEngine.verify_reviewer_signature(attestation,trusted_keys()))
    except (ValueError,KeyError,TypeError,AttributeError):
        valid=False
    return {'valid':valid,'integrity_valid':integrity,'status':'VERIFIED' if valid else 'UNTRUSTED_OR_TAMPERED',
            'scope':'Current reviewed document commitment; no settlement verification'}


class ClaimRegistrationRequest(BaseModel):
    claim_hash: Optional[str] = None
    asset_id: Optional[str] = None
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    claim_type: Optional[str] = None
    quantity: Optional[float] = None
    units: Optional[str] = None
    caller_reference: Optional[str] = None


@router.post("/traceable/claims/register")
def register_claim(req: ClaimRegistrationRequest, reviewer=Depends(require_reviewer)):
    raise HTTPException(410, "Direct caller-authored claims are disabled. Review a source-bound assessment; registration is not settlement.")


# ─── 4. EMBEDPROOF: UNCERTAINTY SCREENING & EVIDENCE BUNDLE ──────────────────

class UncertaintyScreenRequest(BaseModel):
    metric_name: str
    samples: List[float]
    target_threshold: float
    max_uncertainty_ratio: Optional[float] = 0.40


@router.post("/audit/screen-uncertainty", response_model=UncertaintyScreeningResult)
def screen_uncertainty(req: UncertaintyScreenRequest):
    """
    Evaluates simulation samples across P10, P50, and P90 percentiles.
    Determines if claim is SCREEN_PASSED, BORDERLINE_NEEDS_REVIEW, or REJECTED.
    """
    return EmbedProofEngine.screen_uncertainty(
        metric_name=req.metric_name,
        samples=req.samples,
        target_threshold=req.target_threshold,
        max_uncertainty_ratio=req.max_uncertainty_ratio
    )


class VerifyBundleRequest(BaseModel):
    bundle: PortableEvidenceBundle


@router.post("/audit/verify-bundle")
def verify_bundle(req: VerifyBundleRequest):
    """Verifies the AEGIS Canonical Sorted JSON hash of an exported evidence bundle."""
    valid = EmbedProofEngine.verify_bundle_digest(req.bundle)
    return {
        "bundle_id": req.bundle.bundle_id,
        "digest": req.bundle.bundle_digest,
        "valid": valid,
        "signature_valid": EmbedProofEngine.verify_reviewer_signature(req.bundle, trusted_keys()),
        "settlement_eligible": False,
        "status": "CONTENT_HASH_MATCHED" if valid else "HASH_MISMATCH_TAMPERED"
    }


# Assessment orchestration uses the same source reports and claim scopes.
from backend.app.routes.assessment import router as assessment_router, UnifiedWorkflowRequest, execute_unified_workflow
router.include_router(assessment_router)
