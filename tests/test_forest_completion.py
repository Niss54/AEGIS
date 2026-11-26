"""Offline regression tests using retained public-archive evidence, not fresh observations."""
import json
import shutil
import zipfile
from pathlib import Path
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.app.forest import ForestJobService
from backend.app.forest_package import verify_package
from backend.app.routes.forest import router,get_service

ARCHIVE=Path(__file__).resolve().parents[1]/'docs/validation/forest-public-archive-2026-11-24'

@pytest.mark.parametrize('report', [[], None, {'evidence': []},
    {'evidence': {'image.png': None}},
    {'evidence': {'../image.png': {'sha256': 'a'*64}}},
    {'evidence': {'image.png': {'sha256': 123}}}])
def test_package_rejects_malformed_report_shapes(tmp_path, report):
    package = tmp_path/'malformed.zip'
    with zipfile.ZipFile(package, 'w') as archive:
        archive.writestr('report.json', json.dumps(report))
    with pytest.raises(ValueError):
        verify_package(package)

@pytest.fixture
def completed(tmp_path):
    report=json.loads((ARCHIVE/'report.json').read_text(encoding='utf-8'))
    def runner(kind,payload,out):
        if kind=='reproduce':
            return {'reproduced':True,'differences':[],'fresh_cache':True,'source_report_hash':payload['reportHash']}
        for name in report['evidence']:shutil.copy2(ARCHIVE/name,out/name)
        return report
    service=ForestJobService(tmp_path/'jobs',runner=runner)
    job=service.submit(json.loads((ARCHIVE/'input.json').read_text(encoding='utf-8')))
    service.close()
    restarted=ForestJobService(tmp_path/'jobs',runner=runner)
    app=FastAPI();app.include_router(router,prefix='/api/v1');app.dependency_overrides[get_service]=lambda:restarted
    try:yield TestClient(app),restarted,job['job_id']
    finally:restarted.close()

def test_completed_job_restores_and_package_checks_every_image(completed,tmp_path):
    client,service,jid=completed
    assert client.get('/api/v1/forest/jobs').json()[0]['job_id']==jid
    assert client.get('/api/v1/forest/jobs/'+jid).json()['status']=='completed'
    response=client.get('/api/v1/forest/jobs/'+jid+'/package');assert response.status_code==200
    path=tmp_path/'export.zip';path.write_bytes(response.content)
    result=verify_package(path);assert result['images_verified']==12
    assert result['integrity_valid'] and not result['scientifically_reproduced']
    with zipfile.ZipFile(path) as z:contents={n:z.read(n) for n in z.namelist()}
    contents['baseline_rgb.png']=b'tampered'
    bad=tmp_path/'bad.zip'
    with zipfile.ZipFile(bad,'w') as z:
        for name,data in contents.items():z.writestr(name,data)
    with pytest.raises(ValueError,match='Image integrity'):verify_package(bad)
    (service.root/jid/'baseline_rgb.png').write_bytes(b'edited server image')
    assert client.get('/api/v1/forest/jobs/'+jid+'/package').status_code==422

def test_raw_report_upload_preserves_historical_number_serialization(completed):
    client,_,_=completed
    raw=(ARCHIVE/'report.json').read_text(encoding='utf-8')
    result=client.post('/api/v1/forest/check-report-text',json={'report_text':raw})
    assert result.status_code==200 and result.json()['hash_valid'] and result.json()['attestation_valid']
    report=json.loads(raw);report['results']['netGain']=99
    assert not client.post('/api/v1/forest/check-report-text',json={'report_text':json.dumps(report)}).json()['hash_valid']
    assert client.post('/api/v1/forest/check-report-text',json={'report_text':'[]'}).status_code==422

def test_forest_review_handoff_binds_real_report_and_replay(completed,tmp_path,monkeypatch):
    from backend.app.routes.integrated_audit import router as integrated
    import backend.app.routes.forest as forest_route
    client,service,jid=completed
    monkeypatch.setenv('AEGIS_AUDIT_STORAGE',str(tmp_path/'audit'))
    monkeypatch.setattr(forest_route,'get_service',lambda:service)
    client.app.include_router(integrated)
    replay=service.reproduce(jid);service.close()
    request={'asset_id':service.report(jid)['project']['id'],'forest_job_id':jid,'forest_replay_job_id':replay['job_id']}
    result=client.post('/integrated/workflow/execute',json=request)
    assert result.status_code==200,result.text
    value=result.json();assert value['data_mode']=='observed'
    assert value['lifecycle']['independently_reproduced'] and not value['lifecycle']['settlement_eligible']
    assert value['bundle']['active_version']['metrics']['units']=='hectares'
    stored=service.root/replay['job_id']/'result.json';data=json.loads(stored.read_text());data['source_report_hash']='wrong';stored.write_text(json.dumps(data))
    assert client.post('/integrated/workflow/execute',json=request).status_code==422


def test_worker_allocates_new_empty_cache_even_with_reused_output(tmp_path,monkeypatch):
    import sys
    from backend.app import forest_worker
    from backend.app.forest_engine import catalog
    source=tmp_path/'input.json';source.write_text(json.dumps({'reportHash':'fixture-only'}))
    output=tmp_path/'out';seen=[]
    def reproduce(report):
        assert catalog.CACHE.is_dir() and not list(catalog.CACHE.iterdir())
        seen.append(catalog.CACHE)
        (catalog.CACHE/'test-cache-entry').write_text('fixture')
        return []
    monkeypatch.setattr(forest_worker,'reproduce',reproduce)
    monkeypatch.setattr(sys,'argv',['worker','reproduce',str(source),str(output)])
    original=catalog.CACHE
    try:
        for _ in range(2):
            with pytest.raises(SystemExit) as result:forest_worker.main()
            assert result.value.code==0
        assert seen[0]!=seen[1]
    finally:catalog.CACHE=original
