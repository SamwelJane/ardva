// Process trends (control chart per master-record step) and the pack check.
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { TrendChart } from "../components/TrendChart";
import { Banner, Button, ErrorBanner, Empty, Loading, PageHeader, SelectField, TextField } from "../components/ui";
import { Link } from "../lib/router";
import { useApi } from "../lib/useApi";

type Step = { code: string; product: string; seq: number; instruction: string; unit: string | null; min: number | null; max: number | null };
type Chart = {
  n: number; baseline: number; centre: number | null; sigma: number | null; ucl: number | null; lcl: number | null; cpk: number | null; ppk: number | null;
  lsl: number | null; usl: number | null; min_points: number;
  points: { number: string; value: string; within_limits: boolean; rules: number[] }[];
};
const RULES: Record<number, string> = {
  1: "One point beyond 3σ", 2: "Nine points in a row on one side of the centre", 3: "Six points in a row steadily rising or falling",
  4: "Fourteen points alternating up and down", 5: "Two of three points beyond 2σ on one side", 6: "Four of five points beyond 1σ on one side",
  7: "Fifteen points in a row within 1σ", 8: "Eight points in a row beyond 1σ on either side",
};
const f = (v: number | null, d = 3) => (v === null ? "—" : Number(v.toPrecision(d + 1)).toString());

export function ProcessTrends() {
  const steps = useApi<Step[]>("/api/v1/production/trends");
  const [pick, setPick] = useState("");
  const [table, setTable] = useState(false);
  const chosen = steps.data?.find((s) => `${s.code}/${s.seq}` === pick) ?? steps.data?.[0];
  const chart = useApi<Chart>(chosen ? `/api/v1/production/trends/${encodeURIComponent(chosen.code)}/${chosen.seq}` : null);
  const c = chart.data;
  const unit = chosen?.unit ?? "";
  const lines = c ? [
    ...(c.usl !== null ? [{ y: c.usl, label: `USL ${f(c.usl)}`, kind: "spec" as const }] : []),
    ...(c.lsl !== null ? [{ y: c.lsl, label: `LSL ${f(c.lsl)}`, kind: "spec" as const }] : []),
    ...(c.ucl !== null ? [{ y: c.ucl, label: `UCL ${f(c.ucl)}`, kind: "control" as const }] : []),
    ...(c.centre !== null ? [{ y: c.centre, label: `Centre ${f(c.centre)}`, kind: "centre" as const }] : []),
    ...(c.lcl !== null ? [{ y: c.lcl, label: `LCL ${f(c.lcl)}`, kind: "control" as const }] : []),
  ] : [];
  const flagged = c?.points.filter((p) => p.rules.length) ?? [];
  return (
    <>
      <PageHeader title="Process trends" intro="Recorded values of one batch step across batches, as an individuals control chart with the Nelson rules and process capability. New values are checked against the earlier batches as they are recorded." />
      {!steps.data ? <Loading /> : steps.data.length === 0 ? <Empty title="No values to trend">Approved master records with a value step appear here.</Empty> : <>
        <div className="filters">
          <SelectField label="Step" value={chosen ? `${chosen.code}/${chosen.seq}` : ""} onChange={setPick}
                       options={steps.data.map((s) => ({ value: `${s.code}/${s.seq}`, label: `${s.code} step ${s.seq}: ${s.instruction}` }))} />
        </div>
        {!c ? <Loading /> : c.n === 0 ? <Empty title="No batches yet">Values appear once this step is recorded in a batch.</Empty> : <section className="card">
          <div className="card-head"><h2>{chosen?.product}: {chosen?.instruction}</h2>
            <Button onClick={() => setTable(!table)} aria-pressed={table}>{table ? "Show the chart" : "Show as a table"}</Button></div>
          <dl className="facts trend-facts">
            <dt>Batches</dt><dd>{c.n}</dd>
            <dt>Centre and σ (within)</dt><dd>{c.centre === null ? `needs ${c.min_points} earlier batches` : `${f(c.centre)} ${unit}, σ ${f(c.sigma)}, from ${c.baseline} batches`}</dd>
            <dt>Cpk / Ppk</dt><dd>{c.cpk === null ? "—" : `${c.cpk.toFixed(2)} / ${c.ppk?.toFixed(2) ?? "—"}`}</dd>
          </dl>
          {c.centre === null && <Banner>Control limits start once {c.min_points} batches come before the latest; there are {c.n} batches.</Banner>}
          {table
            ? <table className="table"><thead><tr><th>Batch</th><th>Value{unit ? ` (${unit})` : ""}</th><th>Within limits</th><th>Rules broken</th></tr></thead>
                <tbody>{c.points.map((p) => <tr key={p.number}><td>{p.number}</td><td>{Number(p.value)}</td><td>{p.within_limits ? "yes" : "no"}</td>
                  <td>{p.rules.map((r) => RULES[r]).join("; ") || "—"}</td></tr>)}</tbody></table>
            : <TrendChart title={`${chosen?.code} step ${chosen?.seq}`} unit={unit} lines={lines}
                          points={c.points.map((p) => ({ label: p.number, value: Number(p.value), rules: p.rules }))} />}
          {flagged.length > 0 && <><h3>Rules broken</h3><ul className="plain">{flagged.map((p) => (
            <li key={p.number}><strong>{p.number}</strong>: {p.rules.map((r) => RULES[r]).join("; ")}</li>))}</ul></>}
          <p className="hint">Out-of-trend records for new values are listed under <Link to="/modules/production/oot">Out-of-trend results</Link>.</p>
        </section>}
      </>}
    </>
  );
}

type Verdict = { found: boolean; verdict: "ok" | "do_not_supply" | "unknown"; message: string; product?: string; lot_number?: string;
                 expiry_date?: string; status?: string };

export function CheckPack() {
  const [gtin, setGtin] = useState("");
  const [serial, setSerial] = useState("");
  const [out, setOut] = useState<Verdict | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const check = async () => {
    setError(null); setOut(null);
    try {
      setOut(await api.get<Verdict>(`/api/v1/warehouse/verify?gtin=${encodeURIComponent(gtin.trim())}&serial=${encodeURIComponent(serial.trim())}`));
    } catch (e) { setError(e as ApiError); }
  };
  return (
    <>
      <PageHeader title="Check a pack" intro="Enter the GTIN and serial number printed on a pack (or scan its code into the fields) to see whether it is ours and may be supplied." />
      <section className="card">
        <form className="inline-form" onSubmit={(e) => { e.preventDefault(); void check(); }}>
          <TextField label="GTIN" value={gtin} onChange={setGtin} inputMode="numeric" maxLength={14} />
          <TextField label="Serial number" value={serial} onChange={setSerial} maxLength={20} />
          <Button variant="primary" type="submit" disabled={gtin.trim().length !== 14 || serial.trim().length < 8}>Check</Button>
        </form>
        <ErrorBanner error={error} />
        {out && <Banner tone={out.verdict === "ok" ? "success" : "danger"}>
          <strong>{out.verdict === "ok" ? "Genuine and suppliable" : out.verdict === "unknown" ? "Not known" : "Do not supply"}</strong>. {out.message}
          {out.found && <div>{out.product}, lot {out.lot_number}, expiry {out.expiry_date}; pack {String(out.status).replace(/_/g, " ")}.</div>}
        </Banner>}
        <p className="hint">This checks our own records only; it is not connected to a national medicines verification system.</p>
      </section>
    </>
  );
}
