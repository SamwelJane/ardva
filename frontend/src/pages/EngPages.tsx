// Reliability per asset from verified breakdowns.
import { useState } from "react";
import { Empty, Loading, PageHeader, SelectField } from "../components/ui";
import { Link } from "../lib/router";
import { useApi } from "../lib/useApi";

type Row = { asset_id: string; number: string; name: string; failures: number; downtime_hours: number; mtbf_hours: number | null; mtbf_low_hours?: number | null; mtbf_high_hours?: number | null;
             mttr_hours: number | null; availability: number | null; method: string; weibull_shape: number | null; weibull_scale_hours: number | null };

const shape = (b: number | null) => (b === null ? "" : b < 0.95 ? "early-life failures" : b <= 1.05 ? "random failures" : "wear-out");

export function Reliability() {
  const [months, setMonths] = useState("12");
  const rows = useApi<Row[]>(`/api/v1/engineering/reliability?months=${months}`);
  return (
    <>
      <PageHeader title="Reliability" intro="From verified breakdowns: running hours between failures (MTBF), hours to restore (MTTR) and availability per asset. Under the MTBF stands the range that holds the true value with 90 % confidence: few breakdowns make it wide. From five breakdowns a Weibull fit shows whether failures are early-life, random or wear-out." />
      <div className="filters">
        <SelectField label="Period" value={months} onChange={setMonths}
                     options={[["3", "Last 3 months"], ["6", "Last 6 months"], ["12", "Last 12 months"], ["24", "Last 24 months"]].map(([value, label]) => ({ value, label }))} />
      </div>
      {!rows.data ? <Loading /> : rows.data.length === 0 ? <Empty title="No breakdowns in the period">Assets appear here once a breakdown is verified.</Empty> : (
        <table className="table">
          <thead><tr><th>Asset</th><th>Breakdowns</th><th>Downtime (h)</th><th>MTBF (h)</th><th>MTTR (h)</th><th>Availability</th><th>Failure pattern</th></tr></thead>
          <tbody>{rows.data.map((r) => (
            <tr key={r.asset_id}>
              <td><Link to={`/engineering/assets/${r.asset_id}`}>{r.number}</Link><div className="hint">{r.name}</div></td>
              <td>{r.failures}</td><td>{r.downtime_hours}</td><td>{r.mtbf_hours ?? "—"}{r.mtbf_low_hours != null && <div className="hint">{r.mtbf_high_hours != null ? `${r.mtbf_low_hours} to ${r.mtbf_high_hours}` : `at least ${r.mtbf_low_hours}`}</div>}</td><td>{r.mttr_hours ?? "—"}</td>
              <td>{r.availability === null ? "—" : `${(r.availability * 100).toFixed(2)}%`}</td>
              <td>{r.method === "weibull_mrr" ? `β ${r.weibull_shape}, η ${r.weibull_scale_hours} h: ${shape(r.weibull_shape)}` : "needs five breakdowns"}</td>
            </tr>))}</tbody>
        </table>)}
    </>
  );
}
