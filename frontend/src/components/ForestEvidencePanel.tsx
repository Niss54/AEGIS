import { useEffect, useRef, useState } from "react";
import { Download, Leaf, RefreshCw, Upload } from "lucide-react";
import "./ForestEvidencePanel.css";

interface Scene { id: string; datetime?: string; cloud_cover?: number; cloudCover?: number }
interface WindowEvidence { year: number; months: number[]; scenes: Scene[] }
interface ForestReport {
  method: string;
  reportHash: string;
  passed: boolean;
  project: { id: string; name: string; areaHa: number };
  data: { source: string; baseline: WindowEvidence; monitoring: WindowEvidence; drySeason: WindowEvidence };
  results: Record<string, number | null>;
  validation: { boundaryNetGain: Record<string, number | null>; placeboCount: number; placeboPValue: number | null };
  checks: { id: string; label: string; value: number | null; threshold: number; pass: boolean }[];
  evidence?: Record<string, { file: string; sha256: string }>;
}
interface Job {
  job_id: string;
  kind?: "verify" | "reproduce";
  source_report_hash?: string;
  status: "queued" | "running" | "completed" | "failed";
  error?: string;
  report?: ForestReport;
  result?: { reproduced: boolean; differences: string[]; source_report_hash?: string; fresh_cache?: boolean };
}

// An editable case-study boundary, not a claim of a verified environmental outcome.
const EXAMPLE = {
  id: "smritivan-case-study",
  name: "Smritivan, Bhuj: editable case-study area",
  claim: "Assess vegetation change against surrounding land; no certified carbon claim.",
  geometry: { type: "Polygon", coordinates: [[[69.684, 23.240], [69.684, 23.243], [69.694, 23.243], [69.694, 23.240], [69.684, 23.240]]] },
  baseline: { year: 2019, months: [3, 4] },
  monitoring: { year: 2024, months: [3, 4] },
  drySeason: { year: 2025, months: [3, 4] },
};

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(url, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail ?? body?.message ?? `Request failed (${response.status})`;
    const message = Array.isArray(detail)
      ? detail.map((entry: { loc?: (string | number)[]; msg?: string }) => `${entry.loc?.join(".") ?? "Input"}: ${entry.msg ?? "Invalid value"}`).join("; ")
      : typeof detail === "string" ? detail : JSON.stringify(detail);
    throw new Error(message);
  }
  if (body === null) throw new Error("The server returned an unreadable response.");
  return body as T;
}

const pending = (job: Job | null) => job?.status === "queued" || job?.status === "running";
const number = (value: number | null | undefined, digits = 3) => value == null || !Number.isFinite(value) ? "Unavailable" : value.toLocaleString(undefined, { maximumFractionDigits: digits });

function useJobPoll(api: string, job: Job | null, setJob: (job: Job) => void, onError: (message: string) => void) {
  const id = job?.job_id;
  const active = pending(job);
  useEffect(() => {
    if (!id || !active) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const next = await request<Job>(`${api}/jobs/${encodeURIComponent(id)}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setJob(next);
        if (pending(next)) timer = setTimeout(poll, 2500);
      } catch (error) {
        if (!controller.signal.aborted) {
          onError(`Status temporarily unavailable: ${error instanceof Error ? error.message : "Network error"}. Retrying automatically.`);
          timer = setTimeout(poll, 5000);
        }
      }
    };
    timer = setTimeout(poll, 750);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [api, id, active, setJob, onError]);
}

export function ForestEvidencePanel({ backendBase }: { backendBase: string }) {
  const api = `${backendBase}/api/v1/forest`;
  const [projectText, setProjectText] = useState(JSON.stringify(EXAMPLE, null, 2));
  const [health, setHealth] = useState<{ available: boolean; detail: string } | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [reproduction, setReproduction] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [savedJobs,setSavedJobs] = useState<Job[]>([]);
  const [restoreId,setRestoreId] = useState('');
  const [error, setError] = useState("");
  const [hashResult, setHashResult] = useState<{ hash_valid: boolean; attestation_valid: boolean } | null>(null);
  const [uploadBusy, setUploadBusy] = useState(false);
  const lifetime = useRef<AbortController | null>(null);
  const uploadRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    setHealth(null);
    setJob(null);
    setReproduction(null);
    request<{ available: boolean; detail: string }>(`${api}/health`, { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setHealth(value); })
      .catch(reason => { if (!controller.signal.aborted) setHealth({ available: false, detail: reason instanceof Error ? reason.message : "Could not reach the satellite worker." }); });
    return () => controller.abort();
  }, [api]);

  useJobPoll(api, job, setJob, setError);
  useJobPoll(api, reproduction, setReproduction, setError);

  async function submit(reproduce = false) {
    setError("");
    setBusy(true);
    try {
      const signal = lifetime.current?.signal;
      const next = await request<Job>(reproduce ? `${api}/jobs/${job!.job_id}/reproduce` : `${api}/jobs`, {
        method: "POST", signal,
        headers: { "Content-Type": "application/json" },
        ...(reproduce ? {} : { body: JSON.stringify(JSON.parse(projectText)) }),
      });
      if (signal?.aborted) return;
      if (reproduce) setReproduction(next);
      else { setJob(next); setReproduction(null); }
    } catch (reason) {
      if (!lifetime.current?.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not submit the analysis.");
    } finally { if (!lifetime.current?.signal.aborted) setBusy(false); }
  }

  async function loadSaved() {
    setError('');setBusy(true);
    try { setSavedJobs(await request<Job[]>(`${api}/jobs`)); }
    catch(reason) {setError(reason instanceof Error?reason.message:'Could not load jobs');}
    finally {setBusy(false);}
  }
  async function restoreSaved(id:string) {
    setError('');setBusy(true);
    try {
      const restored=await request<Job>(`${api}/jobs/${encodeURIComponent(id)}`);
      if(restored.kind==='reproduce'){
        if(!job?.report)throw new Error('Open the source analysis before its replay.');
        if((restored.result?.source_report_hash??restored.source_report_hash)!==job.report.reportHash)throw new Error('This replay belongs to a different report or lacks a source binding.');
        setReproduction(restored);
      }
      else {setJob(restored);setReproduction(null);}
    } catch(reason) {setError(reason instanceof Error?reason.message:'Could not reopen job');}
    finally {setBusy(false);}
  }

  async function retryStatus() {
    setError("");
    try {
      const target = pending(reproduction) ? reproduction : job;
      if (!target) return;
      const next = await request<Job>(`${api}/jobs/${target.job_id}`, { signal: lifetime.current?.signal });
      if (!lifetime.current?.signal.aborted) {
        if (target === reproduction) setReproduction(next); else setJob(next);
      }
    } catch (reason) { if (!lifetime.current?.signal.aborted) setError(reason instanceof Error ? reason.message : "Status unavailable."); }
  }

  async function checkFile(file?: File) {
    if (!file) return;
    setHashResult(null); setError(""); setUploadBusy(true);
    try {
      if (file.size > 2_000_000) throw new Error("Choose a report JSON smaller than 2 MB.");
      const reportText = await file.text();
      const result = await request<{ hash_valid: boolean; attestation_valid: boolean }>(`${api}/check-report-text`, {
        method: "POST", signal: lifetime.current?.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({report_text:reportText}),
      });
      if (!lifetime.current?.signal.aborted) setHashResult(result);
    } catch (reason) { if (!lifetime.current?.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not check the report."); }
    finally { if (!lifetime.current?.signal.aborted) setUploadBusy(false); if (uploadRef.current) uploadRef.current.value = ""; }
  }

  const report = job?.status === "completed" ? job.report : undefined;
  const working = busy || pending(job) || pending(reproduction);
  const windows = report ? [
    ["Baseline", report.data.baseline], ["Monitoring", report.data.monitoring], ["Later dry season", report.data.drySeason],
  ] as const : [];

  return <section className="forest-panel" aria-labelledby="forest-heading">
    <header className="forest-heading">
      <div><p className="forest-eyebrow"><Leaf size={15} /> SATELLITE EVIDENCE</p><h1 id="forest-heading">Vegetation change, with evidence</h1>
        <p>Compare the project with surrounding land, test the result, and rerun it from the satellite archive.</p></div>
      <span className={`forest-badge ${health?.available ? "good" : "neutral"}`}>{health === null ? "Checking worker..." : health.available ? "Worker available" : "Worker unavailable"}</span>
    </header>
    <p className="forest-notice">This method assesses vegetation and persistent canopy. It does not verify flood protection or certify carbon offsets. A failed check stays a failed check.</p>
    <section className="forest-card"><h2>Saved analyses and replays</h2><p>Jobs remain on this server after navigation or restart. Open the analysis first, then its replay; the assessment checks that their report hashes match.</p>
      <div className="forest-actions"><button className="forest-secondary" disabled={working} onClick={()=>void loadSaved()}>Load saved jobs</button></div>
      <label htmlFor="forest-restore">Job ID</label><input id="forest-restore" value={restoreId} onChange={e=>setRestoreId(e.target.value)}/><button disabled={working||!restoreId} onClick={()=>void restoreSaved(restoreId)}>Open job</button>
      <ul>{savedJobs.map(j=><li key={j.job_id}><button disabled={working} onClick={()=>void restoreSaved(j.job_id)}>{j.kind}: {j.status} ({j.job_id})</button></li>)}</ul>
    </section>
    {report && job && <button className="forest-primary" onClick={() => window.dispatchEvent(new CustomEvent("aegis-evidence-ready", {detail: {asset_id: report.project.id, forest_job_id: job.job_id, ...(reproduction?.status === "completed" && reproduction.result?.reproduced && (reproduction.result?.source_report_hash ?? reproduction.source_report_hash) === report.reportHash ? {forest_replay_job_id: reproduction.job_id} : {})}}))}>Prepare review</button>}
    {health && !health.available && <p role="status" className="forest-message">{health.detail}</p>}
    <div className="forest-grid">
      <section className="forest-card">
        <h2>1. Define the observation</h2>
        <p>Supply a GeoJSON polygon and matching baseline/monitoring months. The later dry-season window must be separate and appropriate for the location. This example is an editable case-study boundary.</p>
        <label htmlFor="forest-project">Project and observation windows (JSON)</label>
        <textarea id="forest-project" spellCheck={false} value={projectText} onChange={event => setProjectText(event.target.value)} disabled={working} />
        <div className="forest-actions"><button className="forest-primary" disabled={working || !health?.available} onClick={() => void submit()}><Leaf size={16} /> {working ? "Analysis in progress..." : "Run satellite verification"}</button></div>
        <p className="forest-small">Retrieves Sentinel-2 imagery. Runs can take several minutes; missing or cloud-covered observations are reported without synthetic substitution.</p>
      </section>
      <section className="forest-card">
        <h2>2. Inspect and reproduce</h2>
        <ol className="forest-steps"><li>Read and mask cloud-free image pixels.</li><li>Subtract the surrounding control-area trend.</li><li>Check scene pairs, boundary changes, placebo areas and later canopy persistence.</li><li>Download the report or rerun its analysis.</li></ol>
        <div aria-live="polite" className="forest-run-status">
          {job ? <><strong>Analysis: {job.status}</strong><p className="forest-small">Job {job.job_id}</p>{job.error && <p role="alert">{job.error}</p>}</> : <p>No satellite analysis has run yet.</p>}
          {reproduction && <><strong>Reproduction: {reproduction.status}</strong>{reproduction.error && <p role="alert">{reproduction.error}</p>}
            {reproduction.result && <><p className={reproduction.result.reproduced ? "forest-good" : "forest-bad"}>{reproduction.result.reproduced ? "Recomputed scientific results match." : "Recomputation did not match."}</p><ul>{reproduction.result.differences.map((difference, index) => <li key={index}>{difference}</li>)}</ul></>}</>}
        </div>
        {(pending(job) || pending(reproduction)) && <button className="forest-secondary" onClick={() => void retryStatus()}><RefreshCw size={15} /> Check status</button>}
        <div className="forest-upload"><h3>Check a downloaded report</h3><p>This checks the report's content hash and derived attestation fields. It does not re-read satellite imagery or prove the reported outcome.</p>
          <input ref={uploadRef} id="forest-upload" type="file" accept=".json,application/json" disabled={uploadBusy} onChange={event => void checkFile(event.target.files?.[0])} />
          <label className="forest-secondary forest-upload-label" htmlFor="forest-upload"><Upload size={15} /> {uploadBusy ? "Checking..." : "Choose report JSON"}</label>
          {hashResult && <div aria-live="polite"><p className={hashResult.hash_valid ? "forest-good" : "forest-bad"}>Content hash: {hashResult.hash_valid ? "matches" : "mismatch"}</p><p className={hashResult.attestation_valid ? "forest-good" : "forest-bad"}>Derived attestation fields: {hashResult.attestation_valid ? "match" : "mismatch"}</p></div>}
        </div>
      </section>
    </div>
    {error && <p role="alert" className="forest-error">{error}</p>}
    {report && job && <>
      <section className="forest-card forest-report">
        <div className="forest-heading"><div><h2>{report.project.name}</h2><p>{report.method} · {number(report.project.areaHa, 2)} ha</p></div><span className={`forest-badge ${report.passed ? "good" : "bad"}`}>{report.passed ? "Vegetation checks passed" : "Vegetation checks failed"}</span></div>
        <div className="forest-metrics">{[
          ["Project NDVI change", report.results.projectDelta], ["Control NDVI change", report.results.controlDelta], ["Net change beyond control", report.results.netGain], ["Pessimistic scene-pair gain", report.results.scenePairNetGainP10],
        ].map(([label, value]) => <div key={String(label)}><span>{label}</span><strong>{number(value as number | null)}</strong></div>)}</div>
        <div className="forest-table-wrap"><table><caption>Verification checks</caption><thead><tr><th scope="col">Check</th><th scope="col">Value</th><th scope="col">Threshold</th><th scope="col">Result</th></tr></thead><tbody>{report.checks.map(check => <tr key={check.id}><th scope="row">{check.label}</th><td>{number(check.value)}</td><td>{check.id === "placebo" ? "≤" : "≥"} {number(check.threshold)}</td><td className={check.pass ? "forest-good" : "forest-bad"}>{check.pass ? "Pass" : "Fail"}</td></tr>)}</tbody></table></div>
        <div className="forest-actions"><a className="forest-primary" href={`${api}/jobs/${job.job_id}/report`} download="forest-report.json"><Download size={16} /> Download evidence report</a><a className="forest-secondary" href={`${api}/jobs/${job.job_id}/package`} download="forest-evidence.zip">Download report and images ZIP</a><button className="forest-secondary" disabled={working || !health?.available} onClick={() => void submit(true)}><RefreshCw size={15} /> Reproduce from imagery</button></div>
        <p className="forest-small">Report digest <code>{report.reportHash}</code>. A digest detects changes; it is not a blockchain receipt or an independent endorsement.</p>
      </section>
      <section className="forest-card"><h2>Satellite evidence</h2><p>{report.data.source}. White outlines mark the project; blue outlines mark the control ring.</p>
        <div className="forest-images">{[["baseline_rgb.png", "Baseline reflectance"], ["monitoring_rgb.png", "Monitoring reflectance"], ["ndvi_change.png", "NDVI change"], ["placebo_test.png", "Placebo comparison"], ["ndvi_histogram.png", "NDVI distribution"]].filter(([file]) => report.evidence?.[file]).map(([file, label]) => <figure key={file}><img src={`${api}/jobs/${job.job_id}/evidence/${encodeURIComponent(file)}`} alt={label} loading="lazy" /><figcaption>{label}</figcaption></figure>)}</div>
        <details><summary>Scene provenance and boundary sensitivity</summary>
          {windows.map(([label, window]) => <div key={label}><h3>{label}: {window.year}, months {window.months.join(", ")}</h3><ul className="forest-scenes">{window.scenes.map(scene => <li key={scene.id}><code>{scene.id}</code>{scene.datetime ? ` · ${scene.datetime}` : ""}</li>)}</ul></div>)}
          <h3>Boundary variants: net NDVI gain</h3><ul>{Object.entries(report.validation.boundaryNetGain).map(([variant, gain]) => <li key={variant}>{variant}: {number(gain)}</li>)}</ul><p>Placebo comparisons: {report.validation.placeboCount}; p-value: {number(report.validation.placeboPValue, 4)}.</p>
        </details>
      </section>
    </>}
  </section>;
}
