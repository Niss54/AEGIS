"""Live disposable-container acceptance. Never points at a hosted environment."""
import concurrent.futures,json,sys,time
from pathlib import Path
import requests
base=sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:8097'
assert base.startswith('http://127.0.0.1:')
auth={'Authorization':'Bearer local-qa-disposable-token'}
checks=[]
def call(method,path,body=None,authenticated=False,status=200):
 r=requests.request(method,base+path,json=body,headers=auth if authenticated else {},timeout=30)
 assert r.status_code==status,(path,r.status_code,r.text[:500])
 checks.append({'path':path,'status':r.status_code})
 return r.json() if 'application/json' in r.headers.get('content-type','') else r.text
call('GET','/health');html=call('GET','/ui');assert '<div id="root">' in html
p='/api/v1/integrated'
call('GET',p+'/audit/reviews',status=401)
plan={'asset_id':'container-qa','operating_day':'2025-01-01','source_id':'explicit-test-fixture','plan':{'demand_litres':[1000000]*24,'pumped_litres':[3000000]*5+[0]*16+[3000000]*3,'grid_intensity_gco2_kwh':[200]*6+[800]*16+[300]*2}}
report=call('POST',p+'/water-accounting/report',plan)
for text in ['$50e3','$50 billion','50000 USD and 20000 CAD']:
 call('POST',p+'/planning/parse-intent',{'query':'Flood protection under '+text,'budget_usd':100000},status=422)
d=call('POST',p+'/traceable/documents',{'filename':'container.csv','content':'field,value,unit\ndepth,2,m\narea,10,m2\n'},True)
d=call('POST',p+'/traceable/documents/'+d['document_id']+'/review',{'expected_revision':d['revision'],'decision':'APPROVED','rationale':'Disposable QA source reviewed for software test.'},True)
proof=call('POST',p+'/traceable/documents/'+d['document_id']+'/disclose',{'fields':['depth']},True)
assert call('POST',p+'/traceable/selective-disclosure/verify',{'proof':proof})['valid']
inputs={'asset_id':'container-qa','water_report':report,'document_calculations':[{'document_id':d['document_id'],'formula':'depth * area','unit':'m3'}]}
b=call('POST',p+'/workflow/execute',inputs,True);bid=b['workflow_id'];path=p+'/audit/reviews/'+bid
e=call('GET',path,authenticated=True)
call('POST',path+'/decision',{'expected_revision':e['revision'],'decision':'APPROVED','rationale':'Disposable QA arithmetic review, no field certification.'},True)
a=call('POST',p+'/audit/archive',{'kind':'assessment','admission':'trusted','keep_latest':0},True);assert a['protected_count']>=1
e=call('GET',path,authenticated=True)
amended=call('POST',path+'/amend',{'expected_revision':e['revision'],'rationale':'QA amendment resets approval for repeat review.','inputs':inputs},True)
assert amended['bundle']['reviewer_approval'] is None
call('GET',path+'/portable-export',authenticated=True)
call('POST',path+'/encrypted-export',{'passphrase':'local-qa-passphrase-only'},True)
start=time.monotonic()
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
 statuses=list(pool.map(lambda _:requests.get(base+'/health',timeout=20).status_code,range(40)))
assert all(x==200 for x in statuses)
result={'checks':checks,'health_requests':40,'health_concurrency':8,'health_seconds':round(time.monotonic()-start,3),'assessment_id':bid,'scope':'local integration and bounded concurrency, not production load or user beta'}
Path('runtime/container-acceptance.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
