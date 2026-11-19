import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { mergeEvidenceDraft } from '../evidenceDraft';
import 'leaflet/dist/leaflet.css';
import './ForestEvidencePanel.css';

function download(value: unknown, filename: string) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download=filename;a.click();URL.revokeObjectURL(url);
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = '';
  for (let i = 0; i < bytes.length; i += 8192) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
  }
  return btoa(binary);
}

const SAMPLE_PLANNING_SITE = {
  site_id: "supply-tank-demo",
  coordinate_system: "EPSG:4326",
  constraints_source_id: "supplied-site-example-not-verified-survey",
  aoi_polygon: {
    type: "Polygon",
    coordinates: [[[72.85, 19.04], [72.853, 19.04], [72.853, 19.043], [72.85, 19.043], [72.85, 19.04]]],
  },
  protected_buildings: [
    {
      type: "Polygon",
      coordinates: [[[72.851, 19.041], [72.852, 19.041], [72.852, 19.042], [72.851, 19.042], [72.851, 19.041]]],
    },
  ],
  protected_roads: [
    {
      type: "LineString",
      coordinates: [[72.8502, 19.0405], [72.8528, 19.0405]],
    },
  ],
  slope_gradient: 0.02,
  soil_infiltration_coeff: 0.18,
  waterlogging_depth_cm: 55,
  budget_usd: 100000,
  planner_intent: "balanced",
  excluded_interventions: [],
};

function PlanMap({plan, input}: {plan:any;input:any}) {
  const ref=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    if (!ref.current || !plan) return;
    const map=L.map(ref.current,{crs:input.coordinate_system==='LOCAL_METRES'?L.CRS.Simple:L.CRS.EPSG3857});
    const layer=L.geoJSON(input.aoi_polygon,{style:{color:'#94a3b8',fillOpacity:.03}}).addTo(map);
    for(const g of input.protected_buildings || []) L.geoJSON(g,{style:{color:'#f87171',fillOpacity:.5}}).addTo(map);
    for(const g of input.protected_roads || []) L.geoJSON(g,{style:{color:'#fb923c',weight:5}}).addTo(map);
    L.geoJSON(plan.geojson_features,{style:{color:'#34d399',fillOpacity:.35},onEachFeature:(feature,polygon)=>{
      const label=document.createElement('span');label.textContent=`${feature.properties.name}: ${feature.properties.area_m2} m², $${feature.properties.cost_usd}`;polygon.bindPopup(label);
    }}).addTo(map);
    map.fitBounds(layer.getBounds(),{padding:[20,20]});
    return ()=>{map.remove();};
  },[plan,input]);
  return <><div ref={ref} style={{height:360,background:'#182338'}} aria-label="Intervention comparison map" />
    <p>Grey: site boundary. Red: supplied buildings. Orange: supplied roads. Green: modeled interventions. Basemap omitted so offline geometry remains inspectable.</p></>;
}

export function EvidenceWorkspace({backendBase,draft,active=true}: {backendBase:string;draft:Record<string,unknown>|null;active?:boolean}) {
  const [tab,setTab]=useState('assessment');
  const [requestText,setRequestText]=useState('');
  const [token,setToken]=useState('');
  const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false);
  const [assessment,setAssessment]=useState<any>(null);
  const [spatialText,setSpatialText]=useState('');const [plans,setPlans]=useState<any[]>([]);const [planInput,setPlanInput]=useState<any>(null);const [selected,setSelected]=useState(0);
  const [intent,setIntent]=useState('');const [riskEvent,setRiskEvent]=useState('');
  const [doc,setDoc]=useState<any>(null);const [formula,setFormula]=useState('');const [unit,setUnit]=useState('m3');const [trace,setTrace]=useState<any>(null);
  const [disclosedFields,setDisclosedFields]=useState<string[]>([]);
  const [documents,setDocuments]=useState<any[]>([]);
  const [docMode,setDocMode]=useState<'auto'|'deterministic'|'ai'>('auto');
  const [correctedValues,setCorrectedValues]=useState<Record<string,string>>({});
  const [osmSummary,setOsmSummary]=useState<any>(null);
  const [conformalModels,setConformalModels]=useState<any[]>([]);
  const [conformalResult,setConformalResult]=useState<any>(null);
  const [conformalHydroInput,setConformalHydroInput]=useState<string>(JSON.stringify({
    coastal:1, elevation_m:8, precip_1d_mm:85, precip_3d_mm:160, precip_7d_mm:280,
    soil_moisture_pct:44, rel_humidity_pct:91, day_of_year:205, discharge_lag_mean_m3s:2.1, target_threshold_m3s:15.0
  },null,2));
  function openDocument(value:any) {setDoc(value);setTrace(null);setFormula('');setReason('');setDisclosedFields([]);setCorrectedValues({});}
  const [queue,setQueue]=useState<any[]>([]);const [review,setReview]=useState<any>(null);const [reason,setReason]=useState('');const [passphrase,setPassphrase]=useState('');
  const [history,setHistory]=useState<any[]>([]);const [amendText,setAmendText]=useState('');
  useEffect(()=>{if(draft){
    setRequestText(previous=>{try{return JSON.stringify(mergeEvidenceDraft(previous?JSON.parse(previous):{},draft),null,2);}catch(e){setError(e instanceof Error?e.message:'Cannot merge source');return previous;}});
    setTab(draft.risk_event_id&&!draft.water_report&&!draft.forest_job_id?'planning':'assessment');
    if(draft.risk_event_id)setRiskEvent(String(draft.risk_event_id));setAssessment(null);
  }},[draft]);
  useEffect(()=>{if(!active){setToken('');setReview(null);setQueue([]);setHistory([]);setAmendText('');setDocuments([]);setDoc(null);setTrace(null);setReason('');setPassphrase('');}},[active]);
  async function api(path:string,body?:unknown) {
    const response=await fetch(`${backendBase}/api/v1/integrated/${path}`,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body===undefined?{}:{body:JSON.stringify(body)})});
    const value=await response.json();if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));return value;
  }
  async function act(fn:()=>Promise<void>) {setBusy(true);setError('');setNotice('');try{await fn();}catch(e){setError(e instanceof Error?e.message:'Request failed');}finally{setBusy(false);}}
  async function compare() {
    const input=JSON.parse(spatialText);setPlans([]);
    const results=[];
    for(const intent of ['flood','ecological','balanced']) results.push(await api(riskEvent?'planning/from-risk/'+encodeURIComponent(riskEvent):'planning/spatial-plan',{...input,planner_intent:intent}));
    setPlanInput(input);setPlans(results);setSelected(0);
  }
  async function decision(choice:string) {
    const value=await api(`audit/reviews/${review.bundle.bundle_id}/decision`,{expected_revision:review.revision,decision:choice,rationale:reason});
    setAssessment(value);setNotice('Reviewer decision saved. No payment or credit issuance occurred.');
    setReview(await api('audit/reviews/'+review.bundle.bundle_id));
    setQueue(await api('audit/reviews'));
  }
  function draftFromReview(bundle:any) {
    const m=bundle.active_version.metrics;
    const payload:Record<string,unknown>={asset_id:bundle.project_id,location_name:bundle.location_name||'',coordinates:bundle.coordinates||{}};
    if(m.data_mode==='supplied'&&m.source_evidence)payload.water_report=m.source_evidence;
    if(m.forest_job_id)payload.forest_job_id=m.forest_job_id;
    if(m.forest_replay_job_id)payload.forest_replay_job_id=m.forest_replay_job_id;
    if(m.spatial_input)payload.spatial_input=m.spatial_input;
    if(m.risk_source?.event_id)payload.risk_event_id=m.risk_source.event_id;
    if(m.document_calculations?.length)payload.document_calculations=m.document_calculations.map((c:any)=>({document_id:c.document_id,formula:c.formula,unit:c.unit}));
    return JSON.stringify(payload,null,2);
  }
  return <section className="forest-panel evidence-workspace" aria-labelledby="workspace-title">
    <h1 id="workspace-title">Planning and evidence review</h1><button disabled={busy} onClick={()=>{setRequestText('');setSpatialText('');setPlans([]);setRiskEvent('');setAssessment(null);setError('');}}>Start new draft</button>
    <p className="forest-notice">Keep supplied calculations, modeled plans and observed imagery distinct. Review approves an assessment. This workspace does not mint credits or confirm transactions.</p>
    <nav aria-label="Evidence workspace"><div className="forest-actions">{['assessment','planning','documents','review'].map(t=><button key={t} disabled={busy} aria-pressed={tab===t} onClick={()=>{setTab(t);setError('');}}>{t[0].toUpperCase()+t.slice(1)}</button>)}</div></nav>
    {error&&<p role="alert" className="forest-bad">{error}</p>}{notice&&<p role="status">{notice}</p>}
    {(tab==='documents'||tab==='review'||tab==='assessment')&&<label>Reviewer credential <input aria-label="Reviewer credential" type="password" autoComplete="off" value={token} onChange={e=>{setToken(e.target.value);setDoc(null);setTrace(null);setReview(null);setQueue([]);setDocuments([]);setReason('');}} style={{width:'100%'}}/><small>Use an operator-enrolled reviewer token. It stays in component memory and is cleared when you leave this workspace.</small></label>}
    {tab==='assessment'&&<div className="forest-card">
      <h2>Prepare a source-bound assessment</h2><p>Start from Water Accounting or Forest Evidence using “Prepare review”. You can also upload an exported water report or attach Split-CQR calibrated screening.</p>
      <label>Import water evidence <input type="file" accept=".json" onChange={e=>{const file=e.target.files?.[0];if(file)void act(async()=>{if(file.size>2000000)throw new Error('Maximum 2 MB');const report=JSON.parse(await file.text());setAssessment(null);setRequestText(JSON.stringify(mergeEvidenceDraft(requestText?JSON.parse(requestText):{},{asset_id:report.scope.asset_id,water_report:report}),null,2));});e.target.value='';}}/></label>
      <details style={{margin:'10px 0',padding:'8px',border:'1px solid rgba(148,163,184,0.25)',borderRadius:'8px'}}>
        <summary><strong>Calibrated Conformal ML Screening (Split-CQR · 90% Interval)</strong></summary>
        <div className="forest-actions" style={{marginTop:'8px'}}>
          <button type="button" disabled={busy} onClick={()=>void act(async()=>{const res=await api('conformal/models');setConformalModels(res.models||[]);})}>Load conformal model cards</button>
          <button type="button" disabled={busy} onClick={()=>void act(async()=>{const payload=JSON.parse(conformalHydroInput);const res=await api('conformal/hydrology',payload);setConformalResult(res);})}>Run calibrated hydrology screening</button>
          <button type="button" disabled={busy} onClick={()=>void act(async()=>{const payload=JSON.parse(conformalHydroInput);const req=requestText?JSON.parse(requestText):{};setRequestText(JSON.stringify(mergeEvidenceDraft(req,{conformal_hydrology:payload}),null,2));setNotice('Verified Split-CQR hydrology screening attached to assessment draft.');})}>Attach calibrated screening to draft</button>
        </div>
        {conformalModels.length>0&&<p style={{fontSize:'0.82rem'}}>Verified models: {conformalModels.map((m:any)=>`${m.model_id} (test cov ${(m.test_with_prior?.coverage_calibrated*100).toFixed(1)}%, sha ${m.artifact_sha256.slice(0,10)})`).join(' · ')}</p>}
        <label>Hydrology CQR features JSON<textarea rows={4} style={{width:'100%'}} value={conformalHydroInput} onChange={e=>setConformalHydroInput(e.target.value)}/></label>
        {conformalResult&&<pre style={{whiteSpace:'pre-wrap',maxHeight:180,overflow:'auto'}}>{JSON.stringify(conformalResult,null,2)}</pre>}
      </details>
      <label htmlFor="assessment-request">Assessment inputs</label><textarea id="assessment-request" rows={12} style={{width:'100%'}} value={requestText} onChange={e=>{setRequestText(e.target.value);setAssessment(null);}}/>
      <button disabled={busy||!requestText} onClick={()=>void act(async()=>{setAssessment(null);setAssessment(await api('workflow/execute',JSON.parse(requestText)));})}>Prepare assessment for review</button>
      {assessment&&<><p role="status">{assessment.status || 'Review saved'}. Settlement: not executed.</p><button onClick={()=>download(assessment.bundle,'assessment.json')}>Export evidence bundle</button><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(assessment.lifecycle||assessment.bundle?.active_version.metrics.lifecycle,null,2)}</pre><ul>{assessment.limitations?.map((x:string)=><li key={x}>{x}</li>)}</ul></>}
    </div>}
    {tab==='planning'&&<div className="forest-card">
      <h2>Compare intervention locations and budgets</h2><p>Supply site_id, aoi_polygon, protected_buildings, protected_roads, constraints_source_id, budget_usd and risk factors — or click <strong>Auto-fetch live OSM &amp; terrain</strong> to query real Overpass buildings/roads and DEM slope for your AOI polygon.</p>
      <label>Server risk event ID (optional) <input value={riskEvent} onChange={e=>{setRiskEvent(e.target.value);setPlans([]);}}/><small>A selected event must lie inside this geographic site. Its modeled depth overrides supplied depth.</small></label>
      <div className="forest-actions">
        <button type="button" disabled={busy} onClick={()=>{setSpatialText(JSON.stringify(SAMPLE_PLANNING_SITE,null,2));setOsmSummary(null);setPlans([]);setError('');}}>Load supplied site example</button>
        <button type="button" disabled={busy||!spatialText} onClick={()=>void act(async()=>{const input=JSON.parse(spatialText);try{const live=await api('planning/auto-fetch',{aoi_polygon:input.aoi_polygon,use_cache:true});setOsmSummary(live);setSpatialText(JSON.stringify({...input,constraints_source_id:live.constraints_source_id,protected_buildings:live.protected_buildings,protected_roads:live.protected_roads,slope_gradient:live.slope_gradient},null,2));setNotice(`Fetched ${live.cached?'cached verified':'live'} OSM (${live.building_count} buildings, ${live.road_count} roads) & DEM slope ${live.slope_gradient}.`);}catch(err){const msg=err instanceof Error?err.message:'Live OSM unavailable';if(msg.includes('LIVE_OSM_UNAVAILABLE')){throw new Error(`${msg} — Public Overpass mirrors are congested right now; retry in a moment or click "Load supplied site example" / supply custom building & road GeoJSON.`);}throw err;}})}>Auto-fetch live OSM &amp; terrain</button>
      </div>
      {osmSummary&&<p style={{fontSize:'0.85rem'}}>Live OSM source: <code>{osmSummary.constraints_source_id}</code> ({osmSummary.building_count} buildings, {osmSummary.road_count} roads, slope {osmSummary.slope_gradient}, elevation {osmSummary.terrain?.mean_elevation_m}m).</p>}
      <label htmlFor="planning-input">Editable site constraints (JSON)</label><textarea id="planning-input" rows={13} style={{width:'100%'}} value={spatialText} onChange={e=>{setSpatialText(e.target.value);setPlans([]);}}/>
      <label>Planning instruction <input value={intent} onChange={e=>setIntent(e.target.value)} placeholder="Reduce flooding under $50k, without trees" style={{width:'100%'}}/></label>
      <button disabled={busy||!spatialText||!intent} onClick={()=>void act(async()=>{setPlans([]);const input=JSON.parse(spatialText);const parsed=await api('planning/parse-intent',{query:intent,budget_usd:input.budget_usd});setSpatialText(JSON.stringify({...input,budget_usd:parsed.budget_usd,planner_intent:parsed.goal,excluded_interventions:parsed.excluded_interventions},null,2));setNotice(`[${parsed.compiler}] `+parsed.limitations+(parsed.tradeoff_analysis?' '+parsed.tradeoff_analysis:''));})}>Parse instruction into editable constraints</button>
      <button disabled={busy||!spatialText} onClick={()=>void act(compare)}>Compare three budget scenarios</button>
      {plans.length>0&&<><table><thead><tr><th>Scenario</th><th>Cost USD</th><th>Modeled storage m³</th><th>Modeled carbon t/year</th></tr></thead><tbody>{plans.map((p,i)=><tr key={i}><td><button onClick={()=>setSelected(i)} aria-pressed={selected===i}>{p.selected_scenario}</button></td><td>{p.budget_allocated_usd}</td><td>{p.total_attenuation_m3}</td><td>{p.annual_carbon_tco2}</td></tr>)}</tbody></table><PlanMap plan={plans[selected]} input={planInput}/><p>{plans[selected].disclaimer}</p><button onClick={()=>download(plans[selected],'modeled-spatial-plan.json')}>Export selected plan</button><button disabled={!planInput} onClick={()=>void act(async()=>{const req=requestText?JSON.parse(requestText):{};const next=mergeEvidenceDraft(req,{asset_id:req.asset_id||planInput.site_id,...(riskEvent?{risk_event_id:riskEvent}:{}),spatial_input:{...planInput,planner_intent:['flood','ecological','balanced'][selected]}});setRequestText(JSON.stringify(next,null,2));setTab('assessment');setNotice('Spatial constraints attached to assessment draft.');})}>Attach constraints to assessment</button></>}
    </div>}
    {tab==='documents'&&<div className="forest-card"><h2>Source quantities and calculation trace</h2>
      <p>Upload UTF-8 <code>.csv</code> (<code>field,value,unit</code>), selectable or scanned <code>.pdf</code>, or <code>.png/.jpg/.webp</code> invoice/log. Text PDFs parse deterministically via <code>pdfplumber</code>; scans/images use Gemini Multimodal (when <code>GEMINI_API_KEY</code> is configured) or local OCR with verbatim snippet &amp; copy-stamp checks. Source hash and original bytes are retained.</p>
      <label>Extraction mode <select value={docMode} onChange={e=>setDocMode(e.target.value as any)}><option value="auto">Auto (local table/text -&gt; AI multimodal)</option><option value="deterministic">Local PDF/CSV/OCR only</option><option value="ai">Gemini AI multimodal + grounding check</option></select></label>
      <input aria-label="Quantity CSV or PDF/Image" type="file" accept=".csv,text/csv,.pdf,application/pdf,.png,.jpg,.jpeg,.webp,image/*" disabled={busy||!token} onChange={e=>{const file=e.target.files?.[0];if(file)void act(async()=>{if(file.size>5000000)throw new Error('Maximum 5 MB');setDoc(null);setTrace(null);if(file.name.toLowerCase().endsWith('.csv')){openDocument(await api('traceable/documents',{filename:file.name,content:await file.text()}));}else{const buf=new Uint8Array(await file.arrayBuffer());openDocument(await api('traceable/documents/upload-binary',{filename:file.name,content_base64:bytesToBase64(buf),mode:docMode}));}});e.target.value='';}}/>
      <button disabled={busy||!token} onClick={()=>void act(async()=>setDocuments(await api('traceable/documents')))}>Load saved documents</button>
      <ul>{documents.map(d=><li key={d.document_id}><button disabled={busy} onClick={()=>void act(async()=>openDocument(await api('traceable/documents/'+d.document_id)))}>{d.filename} · {d.status}</button></li>)}</ul>
      {doc&&<><p>Source SHA-256: <code>{doc.source_sha256}</code> · Method: <code>{doc.extraction_method}</code> · Status: {doc.status}</p>{doc.warnings?.length>0&&<ul role="alert">{doc.warnings.map((w:string,i:number)=><li key={i}>{w}</li>)}</ul>}<pre style={{whiteSpace:'pre-wrap',maxHeight:200,overflow:'auto'}}>{doc.source_text}</pre><table><thead><tr><th>Field</th><th>Value</th><th>Corrected value (optional)</th><th>Unit</th><th>Confidence / Source snippet</th></tr></thead><tbody>{doc.records.map((r:any)=><tr key={r.extraction_id}><td>{r.field_name}</td><td>{r.extracted_value}</td><td><input type="number" step="any" placeholder={String(r.extracted_value)} value={correctedValues[r.field_name]??''} onChange={e=>setCorrectedValues({...correctedValues,[r.field_name]:e.target.value})} style={{width:'100px'}}/></td><td>{r.unit}</td><td><small>{Math.round((r.confidence_score??1)*100)}% · {r.raw_text_snippet}</small></td></tr>)}</tbody></table>
        <label>Review rationale <textarea value={reason} onChange={e=>setReason(e.target.value)} style={{width:'100%'}}/></label><button disabled={busy||reason.length<10} onClick={()=>void act(async()=>{const corr:Record<string,number>={};for(const [k,v] of Object.entries(correctedValues)){if(v.trim()!=='')corr[k]=Number(v);}setDoc(await api(`traceable/documents/${doc.document_id}/review`,{expected_revision:doc.revision,decision:'APPROVED',rationale:reason,...(Object.keys(corr).length?{corrected_values:corr}:{})}));setDocuments(await api('traceable/documents'));})}>Approve source quantities</button><button disabled={busy||reason.length<10} onClick={()=>void act(async()=>{setDoc(await api(`traceable/documents/${doc.document_id}/review`,{expected_revision:doc.revision,decision:'REJECTED',rationale:reason}));setDocuments(await api('traceable/documents'));setNotice('Document rejected and any dependent claims revoked.');})}>Reject / Withdraw document approval</button>
        <p>For new source files, upload another CSV/PDF/Image; the original remains hashed in storage.</p><label>Formula using field names <input value={formula} onChange={e=>{setFormula(e.target.value);setTrace(null);}}/></label><label>Result unit <input value={unit} onChange={e=>{setUnit(e.target.value);setTrace(null);}}/></label><button disabled={busy||doc.status!=='APPROVED'} onClick={()=>void act(async()=>{setTrace(null);setTrace(await api('traceable/calculate',{document_id:doc.document_id,formula,unit}));})}>Calculate and verify units</button>
        <fieldset><legend>Fields to disclose</legend>{doc.records.map((r:any)=><label key={r.field_name}><input type="checkbox" checked={disclosedFields.includes(r.field_name)} onChange={e=>setDisclosedFields(e.target.checked?[...disclosedFields,r.field_name]:disclosedFields.filter(f=>f!==r.field_name))}/>{r.field_name}</label>)}</fieldset>
        <button disabled={busy||doc.status!=='APPROVED'||!disclosedFields.length} onClick={()=>void act(async()=>download(await api(`traceable/documents/${doc.document_id}/disclose`,{fields:disclosedFields}),'selected-fields-proof.json'))}>Export selected fields</button>
        {trace&&<><button disabled={busy} onClick={()=>void act(async()=>{const req=requestText?JSON.parse(requestText):{};const next=mergeEvidenceDraft(req,{document_calculations:[...(req.document_calculations||[]).filter((r:any)=>r.document_id!==doc.document_id),{document_id:doc.document_id,formula,unit}]});setRequestText(JSON.stringify(next,null,2));setTab('assessment');setNotice('Source reference attached. The server recomputes the trace when preparing the assessment.');})}>Attach reviewed calculation to assessment</button><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(trace,null,2)}</pre><button onClick={()=>download(trace,'calculation-trace.json')}>Export calculation trace</button></>}
      </>}
    </div>}
    {tab==='review'&&<div className="forest-card"><h2>Independent review queue</h2><button disabled={busy||!token} onClick={()=>void act(async()=>setQueue(await api('audit/reviews')))}>Load review queue</button><ul>{queue.map(q=><li key={q.bundle_id}><button onClick={()=>void act(async()=>{setReview(await api('audit/reviews/'+q.bundle_id));setReason('');setHistory([]);setAmendText('');})}>{q.asset_id} · {q.status}</button></li>)}</ul>
      <button disabled={busy||!token||!queue.length||queue.length%100!==0} onClick={()=>void act(async()=>setQueue([...queue,...await api('audit/reviews?offset='+queue.length)]))}>Load more reviews</button>
      {review&&<><button onClick={()=>void act(async()=>setHistory(await api(`audit/reviews/${review.bundle.bundle_id}/history`)))}>Load decision history</button><button disabled={!history.length||history.length%100!==0} onClick={()=>void act(async()=>setHistory([...history,...await api(`audit/reviews/${review.bundle.bundle_id}/history?offset=${history.length}`)]))}>Load older decisions</button><button type="button" onClick={()=>setAmendText(draftFromReview(review.bundle))}>Load current inputs into amendment editor</button>
        <h3>Version history ({review.bundle.version_history.length})</h3>
        <table><thead><tr><th>Version</th><th>Author</th><th>Summary</th><th>Version hash</th></tr></thead><tbody>{review.bundle.version_history.map((v:any)=><tr key={v.version_id}><td>v{v.version_id}</td><td>{v.author}</td><td>{v.changes_summary}</td><td><code>{v.version_hash}</code></td></tr>)}</tbody></table>
        <pre style={{maxHeight:250,overflow:'auto'}}>{history.length?JSON.stringify(history,null,2):''}</pre><label>Amendment inputs (complete source request)<textarea rows={8} value={amendText} onChange={e=>setAmendText(e.target.value)} style={{width:'100%'}}/></label><button disabled={busy||!amendText||reason.length<10} onClick={()=>void act(async()=>{setReview(await api(`audit/reviews/${review.bundle.bundle_id}/amend`,{expected_revision:review.revision,rationale:reason,inputs:JSON.parse(amendText)}));setHistory([]);setQueue(await api('audit/reviews'));setNotice('New version saved. Previous approval cleared and dependent claims revoked. Review this version again.');})}>Recompute and save amendment</button><p>Current review decision: {review.bundle.reviewer_approval?.decision || 'PENDING_REVIEW'}. Document bindings valid: {String(review.document_bindings_valid ?? true)}. Authorization current: {String(review.authorization_current ?? false)}. Metrics below preserve the original assessment snapshot before review.</p>{review.linked_claims?.length>0&&<p>Linked accounting claims: {review.linked_claims.map((c:any)=>`${c.claim_id.slice(0,10)}… (${c.status}: ${c.quantity} ${c.units})`).join(', ')}</p>}<p>Exact evidence digest: <code>{review.bundle.bundle_digest}</code></p><pre style={{maxHeight:400,overflow:'auto',whiteSpace:'pre-wrap'}}>{JSON.stringify(review.bundle.active_version.metrics,null,2)}</pre><label>Decision rationale <textarea value={reason} onChange={e=>setReason(e.target.value)} style={{width:'100%'}}/></label><div className="forest-actions">{['APPROVED','REJECTED','CHANGES_REQUESTED'].map(d=><button key={d} disabled={busy||reason.length<10} onClick={()=>void act(()=>decision(d))}>{d.replaceAll('_',' ')}</button>)}</div><button disabled={busy||!review.authorization_current} onClick={()=>void act(async()=>{const res=await api(`traceable/claims/from-assessment/${review.bundle.bundle_id}`,{});setReview(await api('audit/reviews/'+review.bundle.bundle_id));setNotice(`Claim registered (${res.claim_id}): ${res.message}`);})}>Register accounting claim</button><button onClick={()=>void act(async()=>download(await api(`audit/reviews/${review.bundle.bundle_id}/portable-export`),'reviewed-evidence.json'))}>Export current bundle</button><label>Export passphrase (16+ characters)<input type="password" value={passphrase} onChange={e=>setPassphrase(e.target.value)}/></label><button disabled={busy||passphrase.length<16} onClick={()=>void act(async()=>{download(await api(`audit/reviews/${review.bundle.bundle_id}/encrypted-export`,{passphrase}),'encrypted-evidence.json');setPassphrase('');})}>Export encrypted bundle</button></>}
    </div>}
  </section>;
}
