import base64
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from backend.app.routes.integrated_audit import router, WaterReportRequest, water_document
from backend.app.evidence_bundle import EmbedProofEngine, PortableEvidenceBundle
from backend.app.traceable_accounting import DuplicateClaimRegistry, ExtractedDocumentQuantity, TraceableCalculationDAG, CalculationInput
from backend.app.intervention_planner import SpatialSiteInput,plan_spatial_interventions
from backend.app.portable_evidence import encrypt_bundle,decrypt_bundle

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('AEGIS_AUDIT_STORAGE',str(tmp_path/'store'))
    key=Ed25519PrivateKey.generate();private=tmp_path/'key.pem'
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    record={'reviewer_id':'test-auditor','role':'INDEPENDENT_AUDITOR','revoked':False,
        'public_key':base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode(),
        'token_sha256':hashlib.sha256(b'test-only-secret').hexdigest(),'private_key_path':str(private)}
    config=tmp_path/'reviewers.json';config.write_text(json.dumps({'test-key':record}));monkeypatch.setenv('AEGIS_REVIEWERS_FILE',str(config))
    app=FastAPI();app.include_router(router)
    with TestClient(app) as c:
        yield c

AUTH={'Authorization':'Bearer test-only-secret'}

def water():
    return water_document(WaterReportRequest(asset_id='tank',operating_day='2025-01-01',source_id='uploaded-meter-record-not-authenticated',
        plan={'demand_litres':[1000000]*24,'pumped_litres':[3000000]*5+[0]*16+[3000000]*3,
              'grid_intensity_gco2_kwh':[200]*6+[800]*16+[300]*2}))

def test_missing_evidence_and_inline_impersonation_rejected(client):
    assert client.post('/integrated/workflow/execute',json={'asset_id':'tank'}).status_code==422
    for mode in ('observed','made_up_mode','supplied'):
        r=client.post('/integrated/workflow/execute',json={'asset_id':'tank','data_mode':mode,'quantity':999999999,
            'reviewer_id':'fake','reviewer_role':'CERTIFIED_MRV_AUDITOR','reviewer_decision':'APPROVED'})
        assert r.status_code==422

def test_source_bound_workflow_and_authenticated_review(client):
    r=client.post('/integrated/workflow/execute',json={'asset_id':'tank','water_report':water()})
    assert r.status_code==200,r.text
    value=r.json();assert value['data_mode']=='supplied';assert value['status']=='PENDING_REVIEW'
    assert not value['lifecycle']['transaction_confirmed'];assert not value['lifecycle']['independently_reproduced']
    assert value['bundle']['screening'] is None
    bid=value['workflow_id']
    assert client.get('/integrated/audit/reviews').status_code==401
    assert client.get('/integrated/audit/reviews',headers={'Authorization':'Bearer fake'}).status_code==403
    entry=client.get('/integrated/audit/reviews/'+bid,headers=AUTH).json()
    decision={'expected_revision':entry['revision'],'decision':'APPROVED','rationale':'Recomputed source arithmetic. Meter authenticity remains unverified.'}
    assert client.post('/integrated/audit/reviews/'+bid+'/decision',json=decision).status_code==401
    signed=client.post('/integrated/audit/reviews/'+bid+'/decision',json=decision,headers=AUTH)
    assert signed.status_code==200,signed.text
    assert signed.json()['reviewer_approved'] and not signed.json()['settlement_eligible']
    assert client.post('/integrated/audit/reviews/'+bid+'/decision',json=decision,headers=AUTH).status_code==409
    bundle=signed.json()['bundle']
    valid=client.post('/integrated/audit/verify-bundle',json={'bundle':bundle}).json()
    assert valid['signature_valid'] is True
    for field,value in [('project_id','another-project'),('coordinates',{'lat':80.0}),('artifact_manifest',{'fake':'hash'})]:
        changed=PortableEvidenceBundle.model_validate(bundle);setattr(changed,field,value);changed.bundle_digest=changed.compute_digest()
        check=client.post('/integrated/audit/verify-bundle',json={'bundle':changed.model_dump()}).json()
        assert check['valid'] is True and check['signature_valid'] is False

def test_forged_or_wrong_asset_report_rejected(client):
    report=water();report['payload']['result']['saved_co2_grams']='999999999'
    assert client.post('/integrated/workflow/execute',json={'asset_id':'tank','water_report':report}).status_code==422
    assert client.post('/integrated/workflow/execute',json={'asset_id':'other','water_report':water()}).status_code==422

def test_concurrent_registry_and_persistent_allowance(tmp_path):
    path=tmp_path/'claims.sqlite3';a=DuplicateClaimRegistry(path);b=DuplicateClaimRegistry(path)
    args=dict(asset_id=' asset ',period_start='2025-01-01',period_end='2025-01-31',claim_type='water',quantity=10,units='L',max_allowance=10)
    with ThreadPoolExecutor(2) as pool:
        outcomes=list(pool.map(lambda registry:registry.register_semantic_claim(**args)[0],(a,b)))
    assert sorted(outcomes)==[False,True]
    c=DuplicateClaimRegistry(path)
    assert len(c.get_records_for_asset('asset'))==1
    args.update(asset_id='asset',period_start='2025-02-01',period_end='2025-02-28');args.pop('max_allowance')
    assert c.register_semantic_claim(**args)[0] is False
    args['max_allowance']=100
    assert c.register_semantic_claim(**args)[0] is False

def test_revoked_claim_cannot_reactivate_into_overlap():
    r=DuplicateClaimRegistry();args=dict(asset_id='a',period_start='2025-01-01',period_end='2025-01-31',claim_type='water',quantity=10,units='L')
    _,_,cid=r.register_semantic_claim(**args);assert r.revoke_claim(cid,'replace','auditor')[0]
    assert r.register_semantic_claim(**{**args,'period_end':'2025-02-01'})[0]
    assert not r.correct_claim(cid,10,'auditor','reactivate')[0]
    assert sum(x.status=='ACTIVE' for x in r.get_records_for_asset('a'))==1

@pytest.mark.parametrize('field',['protected_buildings','protected_roads'])
def test_protected_geometry_fails_closed(field):
    kwargs={field:[{'type':'Polygon','coordinates':'bad'}]}
    inp=SpatialSiteInput(site_id='a',coordinate_system='LOCAL_METRES',aoi_polygon={'type':'Polygon','coordinates':[[[0,0],[100,0],[100,100],[0,100],[0,0]]]},budget_usd=10000,**kwargs)
    with pytest.raises(ValueError,match='INVALID_PROTECTED'):
        plan_spatial_interventions(inp)

def test_extraction_and_arithmetic_cannot_skip_validation():
    rec=ExtractedDocumentQuantity(extraction_id='a',document_id='b',document_name='x',sha256_checksum='a'*64,raw_text_snippet='-5',field_name='volume',extracted_value=-5,unit='bogus',confidence_score=0)
    with pytest.raises(ValueError):rec.to_calculation_input()
    dag=TraceableCalculationDAG()
    with pytest.raises(ValueError,match='ARITHMETIC'):
        dag.add_node('n','area','a * b',[CalculationInput(name='a',value=2,unit='m'),CalculationInput(name='b',value=3,unit='m')],999,'m2')
    with pytest.raises(ValueError,match='UNIT_MISMATCH'):
        dag.add_node('n','area','a + b',[CalculationInput(name='a',value=2,unit='m'),CalculationInput(name='b',value=3,unit='m2')],5,'m2')

def test_documents_require_authenticated_review_before_trace(client):
    payload={'filename':'quantities.csv','content':'field,value,unit\ndepth,2,m\narea,3,m2\n'}
    assert client.post('/integrated/traceable/documents',json=payload).status_code==401
    upload=client.post('/integrated/traceable/documents',json=payload,headers=AUTH);assert upload.status_code==200,upload.text
    doc=upload.json();calc={'document_id':doc['document_id'],'formula':'depth * area','unit':'m3'}
    assert client.get('/integrated/traceable/documents').status_code==401
    saved=client.get('/integrated/traceable/documents',headers=AUTH).json()
    assert saved[0]['document_id']==doc['document_id']
    reopened=client.get('/integrated/traceable/documents/'+doc['document_id'],headers=AUTH).json()
    assert reopened==doc
    assert client.post('/integrated/traceable/calculate',json=calc,headers=AUTH).status_code==422
    decision={'expected_revision':doc['revision'],'decision':'APPROVED','rationale':'Checked quantities against uploaded original source.'}
    assert client.post('/integrated/traceable/documents/'+doc['document_id']+'/review',json=decision,headers=AUTH).status_code==200
    result=client.post('/integrated/traceable/calculate',json=calc,headers=AUTH)
    assert result.status_code==200,result.text
    assert result.json()['nodes'][0]['result_value']==6
    proof=client.post('/integrated/traceable/documents/'+doc['document_id']+'/disclose',json={'fields':['depth']},headers=AUTH)
    assert proof.status_code==200,proof.text
    assert list(proof.json()['revealed_fields'])==['depth']
    assert client.post('/integrated/traceable/selective-disclosure/verify',json={'proof':proof.json()}).json()['valid'] is True
    assert client.post('/integrated/traceable/documents',json=payload,headers=AUTH).status_code==422

def test_empirical_samples_never_claim_calibration():
    result=EmbedProofEngine.screen_uncertainty('samples',[1,2,3,4,5],3)
    assert result.calibrated_interval is None
    with pytest.raises(ValueError,match='CALIBRATION_UNAVAILABLE'):
        EmbedProofEngine.screen_uncertainty('samples',[1,2,3],2,compute_calibrated_interval=True)

def test_encrypted_bundle_rejects_tampering_and_wrong_secret():
    package=encrypt_bundle({'source':'private'},'long-test-passphrase')
    assert decrypt_bundle(package,'long-test-passphrase')=={'source':'private'}
    with pytest.raises(Exception):decrypt_bundle(package,'wrong-passphrase-long')
    package['nonce']=base64.b64encode(b'0'*12).decode()
    with pytest.raises(Exception):decrypt_bundle(package,'long-test-passphrase')

def test_python_to_node_signature_verification(tmp_path):
    import subprocess
    from pathlib import Path
    from backend.app.portable_evidence import portable_package
    key=Ed25519PrivateKey.generate()
    trust={'key':{'reviewer_id':'r','role':'INDEPENDENT_AUDITOR','public_key':base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode()}}
    bundle=EmbedProofEngine.create_versioned_bundle('unicode','asset','परीक्षण',{'lat':1.0},None,{'small':1e-9,'negative':-0.0,'unicode':'é🌳','large':1e20})
    EmbedProofEngine.sign_off_bundle(bundle,'r','INDEPENDENT_AUDITOR','APPROVED','Signed exact source content.',private_key=key,key_id='key')
    package=portable_package(bundle);p=tmp_path/'package.json';t=tmp_path/'trust.json'
    p.write_text(json.dumps(package,ensure_ascii=False),encoding='utf-8');t.write_text(json.dumps(trust))
    script=Path(__file__).resolve().parents[1]/'scripts/verify-portable.mjs'
    run=subprocess.run(['node',str(script),str(p),str(t)],capture_output=True,text=True)
    assert run.returncode==0,run.stdout+run.stderr
    package['bundle']['project_id']='forged';p.write_text(json.dumps(package),encoding='utf-8')
    assert subprocess.run(['node',str(script),str(p),str(t)],capture_output=True).returncode==1

def test_instruction_compiler_enforces_budget_and_exclusions(client):
    response=client.post('/integrated/planning/parse-intent',json={'query':'Reduce flooding under $50k, without trees','budget_usd':100000})
    assert response.status_code==200,response.text
    assert response.json()['budget_usd']==50000
    assert response.json()['excluded_interventions']==['URBAN_SPONGE_FOREST']
    assert client.post('/integrated/planning/parse-intent',json={'query':'Do something excellent','budget_usd':100000}).status_code==422
    assert client.post('/integrated/planning/parse-intent',json={'query':'Flood protection for INR 50000','budget_usd':100000}).status_code==422

def test_browser_json_roundtrip_and_legacy_water_replay(client):
    import subprocess
    document=water()
    js=subprocess.run(['node','-e',"let s='';process.stdin.on('data',c=>s+=c);process.stdin.on('end',()=>console.log(JSON.stringify(JSON.parse(s))));"],
        input=json.dumps(document),capture_output=True,text=True,check=True)
    roundtrip=json.loads(js.stdout)
    assert client.post('/integrated/water-accounting/replay',json=roundtrip).json()['reproduced']
    assert client.post('/integrated/workflow/execute',json={'asset_id':'tank','water_report':roundtrip}).status_code==200
    from backend.app.routes.integrated_audit import WaterReportRequest
    inputs=document['payload']['inputs']
    legacy=water_document(WaterReportRequest(asset_id='tank',operating_day='2025-01-01',source_id=inputs['source_id'],plan=inputs['plan'],**inputs['policy']),schema_version='aegis-evidence-1')
    assert client.post('/integrated/water-accounting/replay',json=legacy).json()['reproduced']


def test_legacy_action_routes_fail_closed_before_handlers(monkeypatch):
    from backend.app.routes import blockchain, carbon, parametric_oracle
    app=FastAPI()
    for module in (blockchain,carbon,parametric_oracle):
        app.include_router(module.router)
    paths=['/blockchain/anchor','/blockchain/cfmc/retire','/blockchain/settle-relief',
        '/blockchain/cfmc/retire-resilience','/ipfs/store','/blockchain/phase14/pipeline',
        '/blockchain/parametric/settle','/blockchain/parametric/cfmc/evaluate',
        '/blockchain/phase15/pipeline','/carbon/retire','/carbon/auto-offset','/oracle/auto-payout']
    with TestClient(app) as c:
        for path in paths:
            response=c.post(path,json={})
            assert response.status_code==409,(path,response.text)
            assert 'ACTION_NOT_AUTHORIZED' in response.json()['detail']


def test_risk_analysis_never_publishes_or_creates_receipts(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from backend.app.routes import blockchain
    monkeypatch.setattr(blockchain,'analyze_location',AsyncMock(return_value=SimpleNamespace(model_dump=lambda:{'event_id':'modeled-risk'})))
    anchor=AsyncMock(side_effect=AssertionError('Risk analysis must not anchor'))
    publish=Mock(side_effect=AssertionError('Risk analysis must not publish'))
    monkeypatch.setattr(blockchain.chain_client,'anchor_assessment',anchor)
    monkeypatch.setattr(blockchain.ipfs_client,'store_evidence',publish,raising=False)
    app=FastAPI();app.include_router(blockchain.router)
    response=TestClient(app).post('/analyze',json={'lat':19,'lon':72})
    assert response.status_code==200,response.text
    result=response.json();assert result['data_mode']=='modeled'
    assert result['blockchain']['status']=='NOT_SUBMITTED'
    assert result['blockchain']['tx_hash'] is None
    assert result['blockchain']['ipfs_cid'] is None
    assert not result['settlement_eligible']
    anchor.assert_not_called();publish.assert_not_called()


def test_low_level_legacy_signer_cannot_bypass_route_gate():
    from backend.app.blockchain.chain_client import AEGISChainClient
    # No constructor, key or RPC access is needed to reject an unauthorized action.
    client=object.__new__(AEGISChainClient)
    with pytest.raises(ValueError,match='ACTION_NOT_AUTHORIZED'):
        client._create_and_sign_evm_transaction('0x0','mint',[])


def test_risk_plan_binds_server_snapshot_and_site(client,monkeypatch):
    from types import SimpleNamespace
    from backend.app.routes.analyze import HISTORICAL_EVENTS
    snapshot={'event_id':'risk-test','lat':19.005,'lon':72.005,'agent2':{'waterlogging_depth_cm':73}}
    monkeypatch.setitem(HISTORICAL_EVENTS,'risk-test',SimpleNamespace(model_dump=lambda **kw:snapshot))
    spatial={'site_id':'tank','coordinate_system':'EPSG:4326','budget_usd':10000,
        'aoi_polygon':{'type':'Polygon','coordinates':[[[72,19],[72.01,19],[72.01,19.01],[72,19.01],[72,19]]]},
        'protected_buildings':[],'protected_roads':[],'constraints_source_id':'test-supplied-inventory','waterlogging_depth_cm':999}
    response=client.post('/integrated/planning/from-risk/risk-test',json=spatial)
    assert response.status_code==200,response.text
    plan=response.json();assert plan['assumptions']['waterlogging_depth_cm']==73
    assert plan['risk_input_mode']=='modeled_server_event'
    assert plan['risk_source']['snapshot']==snapshot
    assessment=client.post('/integrated/workflow/execute',json={'asset_id':'tank','water_report':water(),'risk_event_id':'risk-test','spatial_input':spatial})
    assert assessment.status_code==200,assessment.text
    metrics=assessment.json()['bundle']['active_version']['metrics']
    assert metrics['risk_source']['digest']==plan['risk_source']['digest']
    assert not assessment.json()['lifecycle']['settlement_eligible']
    assert client.post('/integrated/planning/from-risk/missing',json=spatial).status_code==422
    malformed={**spatial,'aoi_polygon':{'type':'Polygon','coordinates':'bad'}}
    assert client.post('/integrated/planning/from-risk/risk-test',json=malformed).status_code==422
    snapshot['lon']=80
    assert client.post('/integrated/planning/from-risk/risk-test',json=spatial).status_code==422
    snapshot['lon']=72.005;snapshot['agent2']=None
    assert client.post('/integrated/planning/from-risk/risk-test',json=spatial).status_code==422
