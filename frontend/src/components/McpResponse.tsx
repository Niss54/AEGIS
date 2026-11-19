type Schedule = {
  name: string;
  eligible: boolean;
  admissible_savings_grams: string | null;
  water_debt_litres: string;
  first_violation: {code: string; hour: number} | null;
};

export type McpReply = {
  id?: string | number | null;
  jsonrpc?: string;
  error?: {code: number; message: string};
  result?: {data?: {method_version?: string; schedules?: Schedule[]; recommended?: string[]}};
};

const units = (value: string) => BigInt(value).toLocaleString("en-US");

export function McpResponse({reply}: {reply: McpReply}) {
  const data = reply.result?.data;
  const comparison = data?.method_version === "aegis-water-accounting-v1" && Array.isArray(data.schedules) && Array.isArray(data.recommended);
  return <section aria-label="Tool result" aria-live="polite">
    {reply.error && <p role="alert">{reply.error.message}</p>}
    {comparison && <>
      <h4>{data.recommended!.length ? `Recommended: ${data.recommended!.join(", ")}` : "No eligible schedule"}</h4>
      <ul>{data.schedules!.map(schedule => <li key={schedule.name}>
        <strong>{schedule.name}</strong>{" · "}
        {schedule.eligible ? `${units(schedule.admissible_savings_grams!)} g CO₂ modeled savings` :
          `Refused: ${schedule.first_violation?.code}${schedule.first_violation?.hour === 24 ? " at day end" : ` at hour ${schedule.first_violation?.hour}`}`}
        {schedule.water_debt_litres !== "0" && ` · ${units(schedule.water_debt_litres)} L water debt`}
      </li>)}</ul>
    </>}
    <details open={!comparison}>
      <summary>JSON-RPC response</summary>
      <div className="code-snippet-box" style={{maxHeight: "200px", overflow: "auto"}}>
        <pre style={{margin: 0}}>{JSON.stringify(reply, null, 2)}</pre>
      </div>
    </details>
  </section>;
}
