// Everything a search finds, on one page: records of every module the person may read, and controlled documents.
// A number in another record's text leads here; when it names one record or document, that opens at once.
import { useEffect, useState } from "react";
import { query } from "../api/client";
import type { DocumentRow } from "../api/types";
import { currentStatus, useDebounced } from "../components/QuickFind";
import { Chip, Empty, ErrorBanner, Loading, PageHeader, TextField } from "../components/ui";
import { docStatus } from "../lib/docStatus";
import { RECORD_KINDS, type Found } from "../lib/recordLinks";
import { Link, useRouter } from "../lib/router";
import { useCan, useSession } from "../lib/session";
import { useApi } from "../lib/useApi";

export const recordState = (f: Found) => f.status.replace(/_/g, " ");

export function Find() {
  const { path, navigate } = useRouter();
  const { me } = useSession();
  const can = useCan();
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const number = q.get("number") ?? "", asked = number || (q.get("words") ?? "");
  const [text, setText] = useState(asked);
  const typed = useDebounced(text.trim());
  useEffect(() => { setText(asked); }, [asked]);
  useEffect(() => { if (typed !== asked) navigate(`/find${query({ words: typed })}`, { replace: true }); }, [typed]);
  const docsOn = me.modules.some((m) => m.code === "documents") && can("docs.read");
  const long = asked.length > 1;
  const records = useApi<Found[]>(long ? `/api/v1/find${query({ words: asked })}` : null);
  const documents = useApi<DocumentRow[]>(long && docsOn ? `/api/v1/documents${query({ search: asked, limit: 12 })}` : null);
  const found = (Array.isArray(records.data) ? records.data : []).filter((f) => RECORD_KINDS[f.kind]);
  const docs = Array.isArray(documents.data) ? documents.data : [];
  const ready = !long || ((records.data !== undefined || records.error) && (!docsOn || documents.data !== undefined || documents.error));
  const same = (n: string) => n.toLowerCase() === number.toLowerCase();
  const exact = number ? [...found.filter((f) => same(f.number)).map((f) => RECORD_KINDS[f.kind].to(f.id)), ...docs.filter((d) => same(d.number)).map((d) => `/documents/${d.id}`)] : [];
  const only = ready && exact.length === 1 ? exact[0] : null;
  useEffect(() => { if (only) navigate(only, { replace: true }); }, [only]);
  if (only || (number && !ready)) return <Loading />;
  return (
    <>
      <PageHeader title="Search" intro="Records and controlled documents, by number, name, product or batch. Only what your roles let you read is searched." />
      <div className="filters"><TextField label="Search for" value={text} onChange={setText} hint="At least two characters" /></div>
      {!long ? null : !ready ? <Loading /> : <>
        {records.error && <ErrorBanner error={records.error} />}
        {documents.error && <ErrorBanner error={documents.error} />}
        {!records.error && !documents.error && found.length + docs.length === 0 && <Empty title={`Nothing found for "${asked}"`}>
          {number ? "No record you may read has this number. It may belong to a module or department that is not open to you." : "Try a number, or fewer words."}</Empty>}
        {found.length > 0 && <section className="card"><h2>Records</h2><ul className="plain found-list">{found.map((f) => (
          <li key={f.kind + f.id}><div><Link to={RECORD_KINDS[f.kind].to(f.id)}><strong>{f.number}</strong> {f.title}</Link><span className="hint"> {RECORD_KINDS[f.kind].label}</span></div><Chip>{recordState(f)}</Chip></li>))}</ul>
          {found.length >= 12 && <p className="hint">Only the first 12 are shown. Add a word or a number to narrow the search.</p>}</section>}
        {docs.length > 0 && <section className="card"><h2>Controlled documents</h2><ul className="plain found-list">{docs.map((d) => { const st = docStatus(currentStatus(d));
          return <li key={d.id}><div><Link to={`/documents/${d.id}`}><strong>{d.number}</strong> {d.title}</Link></div><Chip tone={st.tone} icon={st.icon}>{st.text}</Chip></li>; })}</ul>
          <p className="card-more"><Link to={`/modules/documents${query({ search: asked })}`}>Search the document register</Link></p></section>}
      </>}
    </>
  );
}
