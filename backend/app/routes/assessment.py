"""One evidence workflow: calculate, preserve sources, review, export. No settlement adapter."""
import uuid
import json
import math
import os
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Header, Request, UploadFile, File, Form
from pydantic import BaseModel, ConfigDict, Field
from backend.app.verification_contract import ClaimScope, VerificationLifecycle, digest
from backend.app.evidence_bundle import EmbedProofEngine, PortableEvidenceBundle
from backend.app.evidence_store import EvidenceStore, require_reviewer, trusted_keys, signing_key, runtime_path
from backend.app.intervention_planner import SpatialSiteInput, plan_spatial_interventions
from backend.app.traceable_accounting import ExtractedDocumentQuantity, TraceableCalculationDAG, CalculationInput, DuplicateClaimRegistry
from backend.app.document_quantities import extract_quantities, extract_document_bytes
from backend.app.portable_evidence import encrypt_bundle
from backend.app.evidence_store import serialized_evidence_mutation
from backend.app.rate_limiter import InMemoryBucketStore

router = APIRouter()
_GUEST_BUCKETS = InMemoryBucketStore()


def _enforce_guest_rate_limit(client_host: str):
    limit_cap = float(os.environ.get('AEGIS_GUEST_RATE_LIMIT', '30'))
    refill = max(0.1, limit_cap / 60.0)
    now = __import__('time').time()
    entry = _GUEST_BUCKETS.get(client_host)
    if entry is None:
        tokens, last_t = limit_cap, now
    else:
        prev_tokens, prev_t, cap, rate = entry
        if cap != limit_cap:
            tokens, last_t = limit_cap, now
        else:
            tokens = min(limit_cap, prev_tokens + max(0.0, now - prev_t) * rate)
            last_t = now
    if tokens < 1.0:
        raise HTTPException(429, 'Too many anonymous workflow submissions; authenticate as a reviewer or wait before retrying.')
    _GUEST_BUCKETS.set(client_host, tokens - 1.0, last_t, limit_cap, refill)

class StrictRequest(BaseModel):
    model_config = ConfigDict(extra='forbid',allow_inf_nan=False)

class DocumentCalculation(StrictRequest):
    document_id: str
    formula: str = Field(min_length=1,max_length=1000)
    unit: str

class UnifiedWorkflowRequest(StrictRequest):
    asset_id: str = Field(min_length=1,max_length=100)
    location_name: str = Field(default='',max_length=200)
    coordinates: dict[str,float] = Field(default_factory=dict)
    water_report: dict | None = None
    forest_job_id: str | None = None
    forest_replay_job_id: str | None = None
    spatial_input: SpatialSiteInput | None = None
    risk_event_id: str | None = Field(default=None,min_length=1,max_length=200)
    simulation_samples: list[float] | None = Field(default=None,min_length=2,max_length=10000)
    target_threshold: float | None = None
    conformal_hydrology: dict | None = None
    conformal_emissions: dict | None = None
    document_calculations: list[DocumentCalculation] = Field(default_factory=list,max_length=20)

@router.post('/workflow/execute')
@serialized_evidence_mutation
def execute_unified_workflow(req: UnifiedWorkflowRequest, request: Request, authorization: str=Header(default='')):
    reviewer=require_reviewer(authorization) if authorization else None
    if not reviewer:
        client_ip = request.client.host if request.client else 'unknown'
        _enforce_guest_rate_limit(client_ip)
    store = EvidenceStore()
    result = build_assessment(req, reviewer)
    exec_fingerprint = digest({
        'request': req.model_dump(mode='json'),
        'source_digest': result['bundle']['active_version']['metrics'].get('source_digest'),
        'lifecycle': result['lifecycle'],
    })
    if not reviewer:
        existing = store.find_guest_by_fingerprint('assessment', exec_fingerprint)
        if existing:
            metrics = existing['active_version']['metrics']
            return {'workflow_id': existing['bundle_id'], 'asset_id': existing['project_id'], 'data_mode': metrics['data_mode'],
                    'lifecycle': metrics['lifecycle'], 'status': 'PENDING_REVIEW' if metrics['lifecycle']['scientific_checks_passed'] else 'REJECTED_CHECKS',
                    'claim_status': 'NOT_SETTLED', 'bundle': existing, 'limitations': metrics['limitations'], 'deduplicated': True}
    try:
        store.put(result['workflow_id'],'assessment',result['bundle'],admission='trusted' if reviewer else 'guest',
                  asset_id=result['asset_id'],fingerprint=exec_fingerprint)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    return result

def build_assessment(req, reviewer=None):
    try:
        if len(req.model_dump_json()) > 2_000_000:
            raise ValueError('Assessment inputs exceed 2 MB')
        if bool(req.water_report) == bool(req.forest_job_id):
            raise ValueError('Supply exactly one water report or completed forest job; observations are never synthesized')
        lifecycle = VerificationLifecycle(computation_completed=True)
        limitations = ['Assessment registration is not credit issuance, certification or transaction confirmation.']
        if req.water_report:
            from backend.app.routes.integrated_audit import replay_water_report
            checked = replay_water_report(req.water_report)
            if not checked.get('reproduced'):
                raise ValueError('Water report integrity or calculation replay failed')
            scope = ClaimScope.model_validate(req.water_report['scope'])
            source = req.water_report
            mode = 'supplied'
            lifecycle.report_hash_matched = True
            lifecycle.scientific_checks_passed = bool(source['payload']['result']['eligible'])
            quantity = max(0,int(source['payload']['result']['saved_co2_grams']))
            units = 'gCO2'
            limitations.append('Water arithmetic was recomputed locally; meter authenticity and independent reproduction are unverified.')
        else:
            from backend.app.routes.forest import get_service
            service = get_service()
            job = service.get(req.forest_job_id)
            if job['status'] != 'completed' or job['kind'] != 'verify' or 'evidence' not in job:
                raise ValueError('Completed forest observations are required')
            source = service.report(req.forest_job_id)
            for name in source.get('evidence',{}):
                service.artifact(req.forest_job_id,name)
            scope = ClaimScope.model_validate(job['evidence']['scope'])
            mode = 'observed'
            lifecycle.report_hash_matched = True
            lifecycle.scientific_checks_passed = source['passed'] is True
            quantity = max(0,float(source['results'].get('additionalCanopyHa') or 0))
            units = 'hectares'
            if req.forest_replay_job_id:
                replay = service.get(req.forest_replay_job_id)
                result = replay.get('result',{})
                if replay['kind'] != 'reproduce' or replay['status'] != 'completed' or result.get('source_report_hash') != source['reportHash']:
                    raise ValueError('Replay must be a completed rerun of this exact source report')
                lifecycle.independently_reproduced = result.get('reproduced') is True and result.get('fresh_cache') is True
            limitations.append('Vegetation change is not causal proof, measured carbon or certified offsets.')
        if scope.asset_id != req.asset_id:
            raise ValueError('Asset identity does not match source evidence')
        plan = None
        risk_source = None
        if req.risk_event_id and not req.spatial_input:
            raise ValueError('Risk-event binding requires a planning site with geographic geometry')
        if req.spatial_input:
            if req.spatial_input.site_id != scope.asset_id:
                raise ValueError('Planning asset must match evidence asset')
            if scope.claim_type == 'vegetation_change' and req.spatial_input.aoi_polygon != source['project']['geometry']:
                raise ValueError('Planning geometry must match the forest observation geometry')
            if req.risk_event_id:
                from backend.app.risk_planning import plan_from_risk
                plan, risk_source = plan_from_risk(req.risk_event_id, req.spatial_input)
            else:
                plan = plan_spatial_interventions(req.spatial_input).model_dump()
            if not plan['candidates'] or not all(c['no_demolition_verified'] for c in plan['candidates']):
                lifecycle.scientific_checks_passed = False
            limitations.append('Planning infrastructure and terrain are supplied; risk and intervention outcomes are modeled. Risk source is bound when a server event is selected.')
        screening = None
        if req.conformal_hydrology is not None:
            screening = EmbedProofEngine.screen_calibrated_hydrology(req.conformal_hydrology)
            if screening.screening_verdict == 'REJECTED':
                lifecycle.scientific_checks_passed = False
            limitations.append(
                f"Screening uses verified split-CQR hydrology model ({screening.calibrated_interval.model_id}, "
                f"measured test coverage {screening.calibrated_interval.measured_test_coverage:.1%})."
            )
        elif req.conformal_emissions is not None:
            screening = EmbedProofEngine.screen_calibrated_emissions(req.conformal_emissions)
            if screening.screening_verdict == 'REJECTED':
                lifecycle.scientific_checks_passed = False
            limitations.append(
                f"Screening uses verified EmbedProof split-CQR emissions model ({screening.calibrated_interval.model_id}, "
                f"measured test coverage {screening.calibrated_interval.measured_test_coverage:.1%})."
            )
        elif req.simulation_samples is not None:
            if req.target_threshold is None:
                raise ValueError('An explicit screening threshold is required')
            screening = EmbedProofEngine.screen_uncertainty('supplied_scenario_samples',req.simulation_samples,req.target_threshold)
            if screening.screening_verdict == 'REJECTED':
                lifecycle.scientific_checks_passed = False
            limitations.append('Screening uses supplied empirical samples, not calibrated prediction intervals.')
        calculations=[]
        if req.document_calculations and not reviewer:
            raise ValueError('Authenticated reviewer required to attach private source documents')
        for calculation in req.document_calculations:
            document=EvidenceStore().get(calculation.document_id)
            trace=calculate_document(calculation,reviewer)
            calculations.append({'document_id':calculation.document_id,'source_sha256':document['source_sha256'],
                'document_revision':EvidenceStore.revision(document),'formula':calculation.formula,'unit':calculation.unit,'trace':trace})
        bundle = EmbedProofEngine.create_versioned_bundle('assessment_'+uuid.uuid4().hex,scope.asset_id,
            req.location_name,req.coordinates,screening,{'scope':scope.model_dump(mode='json'),
                'data_mode':mode,'lifecycle':lifecycle.model_dump(),'source_evidence':source,
                'source_digest':digest(source),'quantity':quantity,'units':units,'spatial_plan':plan,'risk_source':risk_source,
                **({'forest_job_id':req.forest_job_id} if req.forest_job_id else {}),
                **({'forest_replay_job_id':req.forest_replay_job_id} if req.forest_replay_job_id else {}),
                **({'spatial_input':req.spatial_input.model_dump(mode='json')} if req.spatial_input else {}),
                'document_calculations':calculations,'limitations':limitations,'review_policy':'aegis-review-v2'},artifact_manifest={'source.json':digest(source)})
        value = bundle.model_dump(mode='json')
        return {'workflow_id':bundle.bundle_id,'asset_id':scope.asset_id,'data_mode':mode,
            'lifecycle':lifecycle.model_dump(),'status':'PENDING_REVIEW' if lifecycle.scientific_checks_passed else 'REJECTED_CHECKS',
            'claim_status':'NOT_SETTLED','bundle':value,'limitations':limitations}
    except (ValueError,KeyError,RuntimeError) as exc:
        raise HTTPException(422,str(exc)) from exc

@router.post('/planning/from-risk/{event_id}')
def planning_from_risk(event_id: str, req: SpatialSiteInput):
    from backend.app.risk_planning import plan_from_risk
    try:
        plan, source = plan_from_risk(event_id, req)
        return {**plan,'risk_source':source}
    except (ValueError,KeyError,TypeError) as exc:
        raise HTTPException(422,str(exc)) from exc

def configured_claim_policies():
    config=os.environ.get('AEGIS_CLAIM_POLICIES_FILE')
    return json.loads(Path(config).read_text(encoding='utf-8')) if config else {}

def document_bindings_valid(metrics):
    try:
        check_document_bindings(metrics)
        return True
    except ValueError:
        return False

def linked_claims_for_bundle(bundle_id, project_id):
    registry=DuplicateClaimRegistry(runtime_path('claims.sqlite3'))
    return [c.model_dump() for c in registry.get_records_for_asset(project_id) if c.caller_reference==bundle_id]

@router.get('/audit/reviews')
def review_queue(reviewer=Depends(require_reviewer), limit: int=Query(100,ge=1,le=100), offset: int=Query(0,ge=0)):
    return [{'bundle_id':b['bundle_id'],'asset_id':b['project_id'],'revision':EvidenceStore.revision(b),
             'status':b['reviewer_approval']['decision'] if b.get('reviewer_approval') else 'PENDING_REVIEW',
             'document_bindings_valid':document_bindings_valid(b['active_version']['metrics'])} for b in EvidenceStore().list('assessment',limit,offset)]

@router.get('/audit/reviews/{bundle_id}/history')
def assessment_history(bundle_id: str, reviewer=Depends(require_reviewer), limit: int=Query(100,ge=1,le=100), offset: int=Query(0,ge=0)):
    return EvidenceStore().history(bundle_id,limit,offset)

class ArchiveRequest(StrictRequest):
    kind: Literal['assessment', 'document'] = 'assessment'
    admission: Literal['guest', 'trusted'] = 'guest'
    keep_latest: int = Field(default=50, ge=0, le=1000)

@router.post('/audit/archive')
@serialized_evidence_mutation
def archive_evidence(req: ArchiveRequest, reviewer=Depends(require_reviewer)):
    try:
        return EvidenceStore().archive_records(req.kind, req.admission, req.keep_latest)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

def invalidate_claims(bundle, reason, reviewer_id):
    registry=DuplicateClaimRegistry(runtime_path('claims.sqlite3'))
    for claim in registry.get_records_for_asset(bundle.project_id):
        if claim.caller_reference==bundle.bundle_id and claim.status=='ACTIVE':
            ok,message=registry.revoke_claim(claim.claim_id,reason,reviewer_id)
            if not ok:
                raise ValueError(message)

def check_document_bindings(metrics):
    for reference in metrics.get('document_calculations',[]):
        document=EvidenceStore().get(reference['document_id'])
        if document['status']!='APPROVED' or EvidenceStore.revision(document)!=reference['document_revision']:
            raise ValueError('Source document approval changed; amend and review the assessment again')

@router.get('/audit/reviews/{bundle_id}')
def assessment(bundle_id: str, reviewer=Depends(require_reviewer)):
    try:
        value=EvidenceStore().get(bundle_id)
        bundle=PortableEvidenceBundle.model_validate(value)
        docs_valid=document_bindings_valid(value['active_version']['metrics'])
        return {'bundle':value,'revision':EvidenceStore.revision(value),
                'document_bindings_valid':docs_valid,
                'authorization_current':bool(bundle.reviewer_approval and bundle.reviewer_approval.decision=='APPROVED' and docs_valid and EmbedProofEngine.verify_reviewer_signature(bundle,trusted_keys())),
                'linked_claims':linked_claims_for_bundle(bundle.bundle_id,bundle.project_id)}
    except ValueError as exc:
        raise HTTPException(404,str(exc)) from exc

class ReviewDecision(StrictRequest):
    expected_revision: str
    decision: Literal['APPROVED','REJECTED','CHANGES_REQUESTED']
    rationale: str = Field(min_length=10,max_length=4000)

class Amendment(StrictRequest):
    expected_revision: str
    rationale: str = Field(min_length=10,max_length=4000)
    inputs: UnifiedWorkflowRequest

@router.post('/audit/reviews/{bundle_id}/amend')
@serialized_evidence_mutation
def amend_assessment(bundle_id: str, req: Amendment, reviewer=Depends(require_reviewer)):
    store=EvidenceStore()
    try:
        old=store.get(bundle_id)
        if store.revision(old)!=req.expected_revision:
            raise ValueError('STALE_OR_DUPLICATE_RECORD')
        bundle=PortableEvidenceBundle.model_validate(old)
        fresh=PortableEvidenceBundle.model_validate(build_assessment(req.inputs,reviewer)['bundle'])
        if fresh.project_id!=bundle.project_id or fresh.active_version.metrics['scope']!=bundle.active_version.metrics['scope']:
            raise ValueError('Amendment must preserve claim scope; create a separate assessment for a different scope')
        invalidate_claims(bundle,req.rationale,reviewer['reviewer_id'])
        bundle.location_name=fresh.location_name
        bundle.coordinates=fresh.coordinates
        bundle.screening=fresh.screening
        bundle.artifact_manifest=fresh.artifact_manifest
        EmbedProofEngine.append_version(bundle,fresh.active_version.metrics,reviewer['reviewer_id'],req.rationale)
        value=bundle.model_dump(mode='json')
        store.put(bundle_id,'assessment',value,req.expected_revision)
        return {'bundle':value,'revision':store.revision(value),'status':'PENDING_REVIEW'}
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc

@router.post('/audit/reviews/{bundle_id}/decision')
@serialized_evidence_mutation
def review(bundle_id: str, req: ReviewDecision, reviewer=Depends(require_reviewer)):
    store=EvidenceStore()
    try:
        bundle=PortableEvidenceBundle.model_validate(store.get(bundle_id))
        if store.revision(store.get(bundle_id))!=req.expected_revision:
            raise ValueError('STALE_OR_DUPLICATE_RECORD: reload the latest assessment')
        metrics=bundle.active_version.metrics
        if req.decision=='APPROVED':
            check_document_bindings(metrics)
        if req.decision=='APPROVED' and not metrics['lifecycle']['scientific_checks_passed']:
            raise ValueError('Cannot approve failed scientific checks')
        EmbedProofEngine.sign_off_bundle(bundle,reviewer['reviewer_id'],reviewer['role'],req.decision,req.rationale,
            private_key=signing_key(reviewer),key_id=reviewer['key_id'])
        if not EmbedProofEngine.verify_reviewer_signature(bundle,trusted_keys()):
            raise ValueError('Signature or current reviewer trust policy failed')
        if req.decision!='APPROVED':
            invalidate_claims(bundle,req.rationale,reviewer['reviewer_id'])
        store.put(bundle_id,'assessment',bundle.model_dump(mode='json'),req.expected_revision)
        return {'bundle':bundle.model_dump(mode='json'),'reviewer_approved':req.decision=='APPROVED',
                'settlement_eligible':False,'transaction_confirmed':False,'scope':'Reviewer decision only; no settlement adapter exists.'}
    except (ValueError,KeyError) as exc:
        raise HTTPException(409,str(exc)) from exc

class BundleExport(StrictRequest):
    passphrase: str = Field(min_length=16,max_length=500)

@router.post('/audit/reviews/{bundle_id}/encrypted-export')
def encrypted_export(bundle_id: str, req: BundleExport, reviewer=Depends(require_reviewer)):
    try:
        from backend.app.portable_evidence import portable_package
        return encrypt_bundle(portable_package(PortableEvidenceBundle.model_validate(EvidenceStore().get(bundle_id))),req.passphrase)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc

@router.get('/audit/reviews/{bundle_id}/portable-export')
def portable_export(bundle_id: str, reviewer=Depends(require_reviewer)):
    from backend.app.portable_evidence import portable_package
    try:
        return portable_package(PortableEvidenceBundle.model_validate(EvidenceStore().get(bundle_id)))
    except ValueError as exc:
        raise HTTPException(404,str(exc)) from exc

class DocumentUpload(StrictRequest):
    filename: str = Field(min_length=1,max_length=200)
    content: str = Field(min_length=1,max_length=1_000_000)


class DocumentBinaryUpload(StrictRequest):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1, max_length=7_000_000)
    mode: Literal['auto', 'deterministic', 'ai'] = 'auto'


class DocumentReviewDecision(StrictRequest):
    expected_revision: str
    decision: Literal['APPROVED', 'REJECTED', 'CHANGES_REQUESTED']
    rationale: str = Field(min_length=10, max_length=4000)
    corrected_values: dict[str, float] | None = None

@router.get('/traceable/documents')
def list_documents(reviewer=Depends(require_reviewer)):
    return [{'document_id':d['document_id'],'filename':d['filename'],
             'status':d['status'],'source_sha256':d['source_sha256']}
            for d in EvidenceStore().list('document')]

@router.get('/traceable/documents/{document_id}')
def get_document(document_id: str, reviewer=Depends(require_reviewer)):
    try:
        value=EvidenceStore().get(document_id)
        if 'records' not in value or 'source_sha256' not in value:
            raise ValueError('UNKNOWN_DOCUMENT')
        return {**value,'revision':EvidenceStore.revision(value)}
    except ValueError as exc:
        raise HTTPException(404,str(exc)) from exc

@router.post('/traceable/documents')
def upload_document(req: DocumentUpload, reviewer=Depends(require_reviewer)):
    try:
        value=extract_quantities(req.filename,req.content)
        EvidenceStore().put(value['document_id'],'document',value)
        return {**value,'revision':EvidenceStore.revision(value)}
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc


@router.post('/traceable/documents/upload-binary')
def upload_document_binary(req: DocumentBinaryUpload, reviewer=Depends(require_reviewer)):
    """Upload PDF, PNG, JPG, WebP, or CSV encoded as base64 for grounded extraction."""
    import base64
    try:
        raw_bytes = base64.b64decode(req.content_base64, validate=True)
        value = extract_document_bytes(req.filename, raw_bytes, mode=req.mode)
        EvidenceStore().put(value['document_id'], 'document', value)
        return {**value, 'revision': EvidenceStore.revision(value)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/traceable/documents/upload-file')
async def upload_document_file(
    file: UploadFile = File(...),
    mode: str = Form('auto'),
    reviewer=Depends(require_reviewer),
):
    """Multipart upload endpoint supporting CSV, PDF, PNG, JPG, WebP."""
    try:
        if mode not in ('auto', 'deterministic', 'ai'):
            raise ValueError('Invalid extraction mode')
        raw_bytes = await file.read()
        value = extract_document_bytes(file.filename or 'upload.pdf', raw_bytes, mode=mode)
        EvidenceStore().put(value['document_id'], 'document', value)
        return {**value, 'revision': EvidenceStore.revision(value)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@router.post('/traceable/documents/{document_id}/review')
@serialized_evidence_mutation
def review_document(document_id: str, req: DocumentReviewDecision, reviewer=Depends(require_reviewer)):
    try:
        store=EvidenceStore();value=store.get(document_id)
        if store.revision(value)!=req.expected_revision:
            raise ValueError('STALE_OR_DUPLICATE_RECORD')
        for raw in value['records']:
            record=ExtractedDocumentQuantity.model_validate(raw)
            if req.corrected_values and record.field_name in req.corrected_values:
                new_val = float(req.corrected_values[record.field_name])
                if not math.isfinite(new_val) or new_val <= 0:
                    raise ValueError(f"Corrected value for '{record.field_name}' must be positive and finite")
                record.extracted_value = new_val
                record.extraction_method = record.extraction_method + '+human_corrected'
                record.raw_text_snippet = record.raw_text_snippet + f' [human_corrected={new_val}]'
            if req.decision=='APPROVED':
                record.approve(reviewer['reviewer_id'],req.rationale)
                record.to_calculation_input()
            else:
                record.review_status='REJECTED' if req.decision=='REJECTED' else 'PENDING_REVIEW'
                record.requires_human_review=True
            raw.update(record.model_dump())
        value['status']=req.decision
        value.pop('disclosure_record',None)
        value.pop('disclosure_attestation',None)
        if req.decision=='APPROVED':
            from backend.app.traceable_accounting import SelectiveDisclosureEngine
            fields={r['field_name']:{'value':r['extracted_value'],'unit':r['unit'],'source_sha256':value['source_sha256']} for r in value['records']}
            commitment=SelectiveDisclosureEngine.create_record(document_id,fields)
            attestation=EmbedProofEngine.create_versioned_bundle('disclosure_'+uuid.uuid4().hex,document_id,'',{},None,
                {'purpose':'reviewed-document-disclosure-v1','root_commitment':commitment.root_commitment,
                 'source_sha256':value['source_sha256'],'reviewed_records_digest':digest(value['records'])})
            EmbedProofEngine.sign_off_bundle(attestation,reviewer['reviewer_id'],reviewer['role'],'APPROVED',req.rationale,
                private_key=signing_key(reviewer),key_id=reviewer['key_id'])
            value['disclosure_record']=commitment.model_dump(mode='json')
            value['disclosure_attestation']=attestation.model_dump(mode='json')
        offset=0
        while True:
            assessments=store.list('assessment',100,offset)
            for raw in assessments:
                if any(ref['document_id']==document_id for ref in raw['active_version']['metrics'].get('document_calculations',[])):
                    invalidate_claims(PortableEvidenceBundle.model_validate(raw),'Source document review changed: '+req.rationale,reviewer['reviewer_id'])
            if len(assessments)<100:
                break
            offset+=100
        store.put(document_id,'document',value,req.expected_revision)
        return {**value,'revision':EvidenceStore.revision(value)}
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc

@router.post('/traceable/calculate')
def calculate_document(req: DocumentCalculation, reviewer=Depends(require_reviewer)):
    from backend.app.calculation import evaluate_formula
    try:
        document=EvidenceStore().get(req.document_id)
        if document['status']!='APPROVED':
            raise ValueError('Document review is required before arithmetic')
        inputs=[ExtractedDocumentQuantity.model_validate(x).to_calculation_input() for x in document['records']]
        value=evaluate_formula(req.formula,[(x.name,x.value,x.unit) for x in inputs],[],req.unit)
        dag=TraceableCalculationDAG();dag.add_node('result','Document calculation',req.formula,inputs,value,req.unit)
        return dag.export_trace()
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc

@router.post('/traceable/claims/from-assessment/{bundle_id}')
@serialized_evidence_mutation
def register_reviewed_claim(bundle_id: str, reviewer=Depends(require_reviewer)):
    try:
        bundle=PortableEvidenceBundle.model_validate(EvidenceStore().get(bundle_id))
        if not EmbedProofEngine.verify_reviewer_signature(bundle,trusted_keys()) or bundle.reviewer_approval.decision!='APPROVED':
            raise ValueError('A current authenticated approval of this exact assessment is required')
        metrics=bundle.active_version.metrics
        scope=ClaimScope.model_validate(metrics['scope'])
        check_document_bindings(metrics)
        if not metrics['lifecycle']['scientific_checks_passed'] or metrics['data_mode'] not in ('observed','supplied'):
            raise ValueError('Invalid evidence cannot be registered')
        # The server operator sets allowance policies; request bodies cannot increase them.
        policies=configured_claim_policies()
        policy=policies.get(scope.asset_id,{}).get(scope.claim_type)
        if not policy or policy['units']!=metrics['units']:
            raise ValueError('A server-configured asset allowance with matching units is required')
        registry=DuplicateClaimRegistry(runtime_path('claims.sqlite3'))
        ok,message,claim_id=registry.register_semantic_claim(scope.asset_id,str(scope.period_start),str(scope.period_end),
            scope.claim_type,metrics['quantity'],metrics['units'],caller_reference=bundle.bundle_id,max_allowance=policy['max_allowance'])
        if not ok:
            raise ValueError(message)
        return {'claim_id':claim_id,'status':'REGISTERED_ACCOUNTING_RECORD','data_mode':metrics['data_mode'],
                'settlement_eligible':False,'transaction_confirmed':False,'message':'No credits minted or payments executed.'}
    except (ValueError,KeyError) as exc:
        raise HTTPException(409,str(exc)) from exc

@router.get('/traceable/claims')
def list_claims_and_allowances(asset_id: str | None = Query(default=None,max_length=100)):
    registry=DuplicateClaimRegistry(runtime_path('claims.sqlite3'))
    policies=configured_claim_policies()
    claims=[c.model_dump() for c in registry.get_all_records(asset_id)]
    allowances=registry.get_allowance_summary(asset_id,policies)
    return {'claims':claims,'allowances':allowances,'settlement_eligible':False,'transaction_confirmed':False}

class DisclosureRequest(StrictRequest):
    fields: list[str] = Field(min_length=1,max_length=100)

@router.post('/traceable/documents/{document_id}/disclose')
def disclose_document(document_id: str, req: DisclosureRequest, reviewer=Depends(require_reviewer)):
    from backend.app.traceable_accounting import SelectiveDisclosureEngine
    try:
        value=EvidenceStore().get(document_id)
        if value['status']!='APPROVED':
            raise ValueError('Review source quantities before disclosure')
        fields={r['field_name']:{'value':r['extracted_value'],'unit':r['unit'],'source_sha256':value['source_sha256']} for r in value['records']}
        if any(name not in fields for name in req.fields):
            raise ValueError('Unknown field requested')
        from backend.app.traceable_accounting import SelectiveDisclosureRecord
        if not value.get('disclosure_record'):
            raise ValueError('Review this legacy document again to establish a trusted commitment')
        record=SelectiveDisclosureRecord.model_validate(value['disclosure_record'])
        return {**SelectiveDisclosureEngine.generate_proof(record,req.fields),
                'attestation':value['disclosure_attestation']}
    except (ValueError,KeyError) as exc:
        raise HTTPException(422,str(exc)) from exc
