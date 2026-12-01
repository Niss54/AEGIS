"""API journeys must preserve source mode and never manufacture settlement."""
import json
from test_remediation import client,water,AUTH

def test_reject_invalid_physics_without_default_approval(client):
    from backend.app.routes.integrated_audit import WaterReportRequest,water_document
    inputs=water()['payload']['inputs'];inputs['plan']['pumped_litres']=[0]*24
    report=water_document(WaterReportRequest(asset_id='tank',operating_day='2025-01-01',source_id='test',plan=inputs['plan']))
    response=client.post('/integrated/workflow/execute',json={'asset_id':'tank','water_report':report})
    value=response.json();assert value['status']=='REJECTED_CHECKS'
    entry=client.get('/integrated/audit/reviews/'+value['workflow_id'],headers=AUTH).json()
    decision={'expected_revision':entry['revision'],'decision':'APPROVED','rationale':'Trying to approve failed accounting.'}
    assert client.post('/integrated/audit/reviews/'+value['workflow_id']+'/decision',json=decision,headers=AUTH).status_code==409

def test_reviewed_registration_requires_server_policy_and_never_settles(client,tmp_path,monkeypatch):
    value=client.post('/integrated/workflow/execute',json={'asset_id':'tank','water_report':water()}).json()
    bid=value['workflow_id'];entry=client.get('/integrated/audit/reviews/'+bid,headers=AUTH).json()
    endpoint='/integrated/traceable/claims/from-assessment/'+bid
    assert client.post(endpoint,headers=AUTH).status_code==409
    decision={'expected_revision':entry['revision'],'decision':'APPROVED','rationale':'Approved arithmetic only; source is supplied.'}
    assert client.post('/integrated/audit/reviews/'+bid+'/decision',json=decision,headers=AUTH).status_code==200
    assert client.post(endpoint,headers=AUTH).status_code==409
    policy=tmp_path/'policies.json';policy.write_text(json.dumps({'tank':{'water_pumping_accounting':{'units':'gCO2','max_allowance':10000000}}}));monkeypatch.setenv('AEGIS_CLAIM_POLICIES_FILE',str(policy))
    response=client.post(endpoint,headers=AUTH);assert response.status_code==200,response.text
    assert not response.json()['settlement_eligible'] and not response.json()['transaction_confirmed']
    assert client.post(endpoint,headers=AUTH).status_code==409

def test_unavailable_forest_never_falls_back_to_synthetic(client):
    response=client.post('/integrated/workflow/execute',json={'asset_id':'forest','forest_job_id':'invalid'})
    assert response.status_code==422
