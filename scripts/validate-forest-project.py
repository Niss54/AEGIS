"""Run a real archive analysis, replay and package check through durable job services."""
import json,time,sys
from pathlib import Path
from backend.app.forest import ForestJobService
from backend.app.forest_package import verify_package
root=Path(sys.argv[1]);root.mkdir(parents=True,exist_ok=True)
project=json.loads(Path('docs/validation/forest-public-archive-2026-11-24/input.json').read_text(encoding='utf-8'))
service=ForestJobService(root)
def wait(job):
    while True:
        state=service.get(job['job_id'])
        if state['status']=='failed':raise RuntimeError(state.get('error'))
        if state['status']=='completed':return state
        time.sleep(2)
try:
    initial=service.submit(project);print(json.dumps({'analysis_job':initial['job_id']}),flush=True)
    analysis=wait(initial);print(json.dumps({'report_hash':analysis['report']['reportHash'],'checks_pass':analysis['report']['passed']}),flush=True)
    package=service.package(initial['job_id']);integrity=verify_package(package)
    replay=wait(service.reproduce(initial['job_id']))
    evidence={'analysis_job':initial['job_id'],'replay_job':replay['job_id'],'package_integrity':integrity,'replay':replay['result']}
    (root/'acceptance.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8');print(json.dumps(evidence),flush=True)
    if not analysis['report']['passed'] or not replay['result']['reproduced']:raise SystemExit(1)
finally:service.close()
