import { useState } from "react";
import "./ForestEvidencePanel.css";

const sample = {
  asset_id: "supply-tank-demo", operating_day: "2025-01-01", source_id: "user-supplied-example",
  initial_m3: 12000, reserve_m3: 5000, capacity_m3: 24000, pump_max_m3: 6000, energy_wh_per_m3: 350,
  plan: { demand_litres: Array(24).fill(1000000), pumped_litres: [...Array(5).fill(3000000), ...Array(16).fill(0), ...Array(3).fill(3000000)],
    grid_intensity_gco2_kwh: [...Array(6).fill(200), ...Array(16).fill(800), 300, 300] },
};

const deficitSample = {
  ...sample,
  source_id: "simulated-water-debt-example",
  plan: { ...sample.plan, pumped_litres: Array(24).fill(800000) },
};

export function WaterAccountingPanel({ backendBase }: { backendBase: string }) {
  const [input, setInput] = useState(JSON.stringify(sample, null, 2));
  const [document, setDocument] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [replay, setReplay] = useState<string>("");
  async function request(endpoint: string, body: unknown) {
    const r = await fetch(`${backendBase}/api/v1/integrated/water-accounting/${endpoint}`, { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body) });
    const value = await r.json();
    if (!r.ok) throw new Error(typeof value.detail === "string" ? value.detail : JSON.stringify(value.detail));
    return value;
  }
  async function evaluate() {
    setBusy(true); setError(""); setDocument(null); setReplay("");
    try { setDocument(await request("report", JSON.parse(input))); }
    catch (e) { setError(e instanceof Error ? e.message : "Evaluation unavailable"); }
    finally { setBusy(false); }
  }
  async function verify(file?: File) {
    if (!file) return;
    setError(""); setReplay("");
    try {
      if (file.size > 2000000) throw new Error("Report exceeds 2 MB");
      const value = await request("replay", JSON.parse(await file.text()));
      setReplay(value.reproduced ? "Supplied-input calculation reproduced. Source authenticity remains unverified." : "Report rejected: integrity or calculation mismatch.");
    } catch (e) { setError(e instanceof Error ? e.message : "Replay unavailable"); }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(document, null, 2)], {type: "application/json"}));
    const link = window.document.createElement("a"); link.href = url; link.download = "water-evidence.json"; link.click(); URL.revokeObjectURL(url);
  }
  const result = document?.payload?.result;
  return <section className="forest-panel" aria-labelledby="water-heading">
    <h1 id="water-heading">Water balance and carbon accounting</h1>
    <p className="forest-notice">Retrospective supply-tank calculation using your inputs. This does not authenticate meters, measure avoided emissions, model flood drainage or authorize payments. The examples are simulated.</p>
    <div className="forest-actions">
      <button type="button" className="forest-secondary" disabled={busy} onClick={() => { setInput(JSON.stringify(sample, null, 2)); setDocument(null); setReplay(""); setError(""); }}>Load valid simulated example</button>
      <button type="button" className="forest-secondary" disabled={busy} onClick={() => { setInput(JSON.stringify(deficitSample, null, 2)); setDocument(null); setReplay(""); setError(""); }}>Load deficit refusal example</button>
    </div>
    <label htmlFor="water-input">Asset, day, policy and 24 hourly values</label>
    <textarea id="water-input" value={input} onChange={e => setInput(e.target.value)} rows={18} style={{width: "100%", fontFamily: "monospace"}} />
    <button className="forest-primary" disabled={busy} onClick={evaluate}>{busy ? "Evaluating…" : "Check exact supplied plan"}</button>
    <label style={{display: "block", marginTop: 16}}>Replay an exported report <input type="file" accept=".json,application/json" onChange={e => { void verify(e.target.files?.[0]); e.target.value = ""; }} /></label>
    {error && <p role="alert" className="forest-error">{error}</p>}{replay && <p role="status" className="forest-message">{replay}</p>}
    {result && <div className="forest-card">
      <div className="forest-heading"><h2>{result.eligible ? "Accounting constraints passed" : "Plan rejected"}</h2><span className={`forest-badge ${result.eligible ? "good" : "bad"}`}>{result.data_mode} · settlement: false</span></div>
      <div className="forest-metrics">
        <div><span>Attributed savings</span><strong>{result.saved_co2_grams} gCO₂</strong></div>
        <div><span>Baseline / Operated</span><strong>{result.baseline_co2_grams} / {result.operated_co2_grams} g</strong></div>
        <div><span>Energy / Peak</span><strong>{result.total_energy_kwh} kWh · {result.peak_hourly_kw} kW</strong></div>
        <div><span>Water debt / Surplus</span><strong>{result.water_debt_litres} / {result.terminal_surplus_litres} L</strong></div>
      </div>
      <p>Final storage: {result.final_litres} L (initial {result.initial_litres} L, range {result.minimum_litres}–{result.maximum_litres} L). Attributed reduction: {result.reduction_pct}%.</p>
      <p>Claim ID: <code>{document.claim_id}</code>. Review and settlement authorization: absent.</p>
      <div className="forest-actions">
        <button className="forest-secondary" onClick={download}>Download replayable evidence</button>
        <button className="forest-primary" onClick={() => window.dispatchEvent(new CustomEvent("aegis-evidence-ready", {detail: {asset_id: document.scope.asset_id, water_report: document}}))}>Prepare review</button>
      </div>
      <ul>{result.violations.map((v: any, i: number) => <li key={i} className="forest-bad">Hour {v.hour}: {v.code} · {v.detail}</li>)}</ul>
      <div className="forest-table-wrap"><table><thead><tr><th>Hour</th><th>Demand (L)</th><th>Pumped (L)</th><th>Grid (gCO₂/kWh)</th><th>Storage after (L)</th></tr></thead><tbody>
        {document.payload.inputs.plan.demand_litres.map((d: number, i: number) => <tr key={i}><td>{i}</td><td>{d}</td><td>{document.payload.inputs.plan.pumped_litres[i]}</td><td>{document.payload.inputs.plan.grid_intensity_gco2_kwh[i]}</td><td>{result.storage_trajectory_litres[i + 1]}</td></tr>)}
      </tbody></table></div>
    </div>}
  </section>;
}
