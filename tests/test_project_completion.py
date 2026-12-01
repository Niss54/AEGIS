import json
import pytest
from tests.test_remediation import client, AUTH, water
from backend.app.evidence_store import EvidenceStore, runtime_path
from backend.app.traceable_accounting import DuplicateClaimRegistry, SelectiveDisclosureEngine
from backend.app.planning_intent import compile_constraints

@pytest.mark.parametrize('amount',['$50k','$ 50k','50k USD','$50,000','USD 50,000'])
def test_budget_forms(amount):
    assert compile_constraints('Flood protection under '+amount,100000).budget_usd==50000

@pytest.mark.parametrize('amount',['$50,00','$-50','USD -50','$50k and $60k'])
def test_budget_rejects_ambiguity(amount):
    with pytest.raises(ValueError):compile_constraints('Flood protection '+amount,100000)

def approved_document(client):
    d=client.post('/integrated/traceable/documents',headers=AUTH,json={'filename':'q.csv','content':'field,value,unit\ndepth,2,m\narea,3,m2\n'}).json()
    return client.post('/integrated/traceable/documents/'+d['document_id']+'/review',headers=AUTH,json={'expected_revision':d['revision'],'decision':'APPROVED','rationale':'Checked against supplied source quantities.'}).json()

def test_disclosure_trust_and_revocation(client):
    d=approved_document(client);path='/integrated/traceable/documents/'+d['document_id']
    proof=client.post(path+'/disclose',headers=AUTH,json={'fields':['depth']}).json()
    again=client.post(path+'/disclose',headers=AUTH,json={'fields':['area']}).json()
    assert proof['root_commitment']==again['root_commitment']
    verify=lambda p:client.post('/integrated/traceable/selective-disclosure/verify',json={'proof':p}).json()['valid']
    assert verify(proof)
    fake=SelectiveDisclosureEngine.generate_proof(SelectiveDisclosureEngine.create_record(d['document_id'],{'depth':999}),['depth'])
    fake['attestation']=proof['attestation']
    assert not verify(fake)
    assert client.post(path+'/review',headers=AUTH,json={'expected_revision':d['revision'],'decision':'REJECTED','rationale':'Source quantity review withdrawn.'}).status_code==200
    assert not verify(proof)

def test_amendment_claim_revocation_and_document_binding(client,tmp_path,monkeypatch):
    d=approved_document(client)
    inputs={'asset_id':'tank','water_report':water(),'document_calculations':[{'document_id':d['document_id'],'formula':'depth * area','unit':'m3'}]}
    assert client.post('/integrated/workflow/execute',json=inputs).status_code==422
    result=client.post('/integrated/workflow/execute',json=inputs,headers=AUTH)
    assert result.status_code==200,result.text
    b=result.json()['bundle'];bid=b['bundle_id'];base='/integrated/audit/reviews/'+bid
    assert b['active_version']['metrics']['document_calculations'][0]['trace']['nodes'][0]['result_value']==6
    entry=client.get(base,headers=AUTH).json()
    assert client.post(base+'/decision',headers=AUTH,json={'expected_revision':entry['revision'],'decision':'APPROVED','rationale':'Source evidence reviewed for accounting only.'}).status_code==200
    scope=b['active_version']['metrics']['scope'];policy=tmp_path/'policy.json'
    policy.write_text(json.dumps({'tank':{scope['claim_type']:{'units':'gCO2','max_allowance':1e12}}}))
    monkeypatch.setenv('AEGIS_CLAIM_POLICIES_FILE',str(policy))
    assert client.post('/integrated/traceable/claims/from-assessment/'+bid,headers=AUTH).status_code==200
    archived=client.post('/integrated/audit/archive',headers=AUTH,json={'kind':'assessment','admission':'trusted','keep_latest':0})
    assert archived.status_code==200
    assert archived.json()['protected_count']==1
    assert archived.json()['archived_count']==0
    entry=client.get(base,headers=AUTH).json()
    amendment={'expected_revision':entry['revision'],'rationale':'Recompute source evidence with updated location label.','inputs':{**inputs,'location_name':'Revised label'}}
    result=client.post(base+'/amend',headers=AUTH,json=amendment)
    assert result.status_code==200,result.text
    assert result.json()['bundle']['active_version']['version_id']==2
    assert result.json()['bundle']['reviewer_approval'] is None
    assert DuplicateClaimRegistry(runtime_path('claims.sqlite3')).get_records_for_asset('tank')[0].status=='REVOKED'
    assert client.post(base+'/amend',headers=AUTH,json=amendment).status_code==409
    assert len(client.get(base+'/history',headers=AUTH).json())==2
    assert len(client.get('/integrated/audit/reviews?limit=1',headers=AUTH).json())==1
    assert client.get('/integrated/audit/reviews?offset=1',headers=AUTH).json()==[]

def test_guest_capacity_cannot_exhaust_reviewer_document_storage(tmp_path):
    store=EvidenceStore(tmp_path/'quota.sqlite3')
    for i in range(100):store.put(str(i),'assessment',{'id':i},admission='guest')
    with pytest.raises(ValueError):store.put('overflow','assessment',{},admission='guest')
    store.put('trusted','assessment',{})
    store.put('document','document',{})
    assert store.get('document')=={}

def test_withdrawn_approval_revokes_registered_claim(client,tmp_path,monkeypatch):
    response=client.post('/integrated/workflow/execute',json={'asset_id':'tank','water_report':water()}).json()
    bid=response['workflow_id'];base='/integrated/audit/reviews/'+bid
    scope=response['bundle']['active_version']['metrics']['scope']
    policy=tmp_path/'policy.json';policy.write_text(json.dumps({'tank':{scope['claim_type']:{'units':'gCO2','max_allowance':1e12}}}))
    monkeypatch.setenv('AEGIS_CLAIM_POLICIES_FILE',str(policy))
    entry=client.get(base,headers=AUTH).json()
    assert client.post(base+'/decision',headers=AUTH,json={'expected_revision':entry['revision'],'decision':'APPROVED','rationale':'Reviewed supplied accounting evidence.'}).status_code==200
    assert client.post('/integrated/traceable/claims/from-assessment/'+bid,headers=AUTH).status_code==200
    entry=client.get(base,headers=AUTH).json()
    assert client.post(base+'/decision',headers=AUTH,json={'expected_revision':entry['revision'],'decision':'REJECTED','rationale':'Withdraw approval after source review.'}).status_code==200
    assert DuplicateClaimRegistry(runtime_path('claims.sqlite3')).get_records_for_asset('tank')[0].status=='REVOKED'
    assert client.post('/integrated/traceable/claims/from-assessment/'+bid,headers=AUTH).status_code==409


def test_archive_preserves_approved_source_documents(tmp_path):
    store=EvidenceStore(tmp_path/'archive.sqlite3')
    store.put('approved','document',{'status':'APPROVED'})
    store.put('pending','document',{'status':'PENDING_REVIEW'})
    result=store.archive_records('document','trusted',0)
    assert result=={'archived_count':1,'remaining_count':1,'protected_count':1}
    assert store.get('approved')['status']=='APPROVED'
    with pytest.raises(ValueError):store.get('pending')
