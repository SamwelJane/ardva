// What the SOP screens share: the state of a line, the bar of a group of lines, and the signed decisions on a line.
import { useState } from "react";
import { api, query } from "../api/client";
import type { DocumentRow } from "../api/types";
import { STAGE, STATE, STATES, type State } from "../lib/sopWords";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";
import { useDebounced } from "./QuickFind";
import { SignatureDialog } from "./SignatureDialog";
import { Chip, SelectField, TextField } from "./ui";

export type Cited = { code: string; clause: string | null };
export type Line = { id: string; code: string; title: string; area: string; basis: string; catalogue_code: string | null; topic_code: string | null; reference_codes: string[]; references: Cited[]; site_id: string | null; site_name: string | null;
  department_id: string | null; department_name: string | null; department_shown: string; library_department: string | null; site_wide: boolean; shared_names: string[]; owner_id: string | null; owner_name: string | null; target_date: string | null;
  state: State; stage: string; decision_id: string | null; decision_kind: string | null; decision_basis: string | null; decision_reason: string | null; decided_at: string | null; decided_by_name: string | null; decision_row_version: number | null;
  document_id: string | null; document_number: string | null; document_title: string | null; document_status: string | null; document_hidden: boolean; effective_version: number | null; effective_edition: string | null; effective_at: string | null; open_version: number | null; open_status: string | null; planned_from: string | null;
  review_due: string | null; review_overdue: boolean; late: boolean; impacts_open: number; changed_at: string; row_version: number };
export type Counts = Record<State, number> & { total: number; applicable: number; percent: number | null };

export const StateChip = ({ state }: { state: State }) => <Chip tone={STATE[state].tone} icon={state === "being_written" ? "pencil" : undefined}>{STATE[state].text}</Chip>;
export const StageNote = ({ line }: { line: Pick<Line, "state" | "stage"> }) => ["covered", "not_applicable"].includes(line.state) && line.stage !== "under_revision" ? null : <div className="hint">{STAGE[line.stage]?.text}</div>;
export const percentText = (c: Pick<Counts, "percent">) => (c.percent === null ? "—" : `${c.percent}%`);

/** How a group of lines stands. Lines that do not apply are not in the bar, as they are not in the percentage. */
export function StateBar({ counts, name }: { counts: Counts; name: string }) {
  let x = 0;
  const parts = STATES.filter(([s]) => s !== "not_applicable" && counts[s] > 0).map(([s, w]) => { const wide = (counts[s] / counts.applicable) * 1000, at = x; x += wide; return { s, w, at, wide }; });
  return <svg className="state-bar" viewBox="0 0 1000 12" preserveAspectRatio="none" role="img" aria-label={`${name}: ${counts.applicable ? parts.map((p) => `${counts[p.s]} ${p.w.text.toLowerCase()}`).join(", ") : "nothing applies"}`}>
    <rect className="bar-none" width="1000" height="12" />{parts.map((p) => <rect key={p.s} className={`bar-${p.s}`} x={p.at} width={p.wide} height="12"><title>{`${p.w.text}: ${counts[p.s]} of ${counts.applicable}`}</title></rect>)}</svg>;
}

/** The one choice of a document: searched on the server, so no document is missing from the list. */
export function DocumentChoice({ value, label, first, onChange }: { value: string; label: string; first?: { id: string; text: string } | null; onChange: (id: string) => void }) {
  const [words, setWords] = useState(""), typed = useDebounced(words), [kept, setKept] = useState(first ?? null);
  const found = useApi<DocumentRow[]>(`/api/v1/documents${query({ search: typed, limit: 50, sort: "number" })}`);
  const options = (found.data ?? []).filter((d) => d.status !== "retired").map((d) => ({ value: d.id, label: `${d.number} ${d.title}${d.effective_version ? "" : " (not in use yet)"}` }));
  if (kept && !options.some((o) => o.value === kept.id)) options.unshift({ value: kept.id, label: kept.text });
  return <><TextField label="Find a document" type="search" value={words} onChange={setWords} placeholder="Number or words of the title" />
    <SelectField label={label} value={value} options={[{ value: "", label: found.loading ? "Searching…" : "Choose a document" }, ...options]} hint="The first 50 that match. Retired documents cannot be chosen."
      onChange={(id) => { const o = options.find((x) => x.value === id); if (o) setKept({ id, text: o.label }); onChange(id); }} /></>;
}

/** A signed decision: this document covers the line, or the line does not apply. */
export function DecisionDialog({ line, kind, onClose, onDone }: { line: Line; kind: "document" | "not_applicable"; onClose: () => void; onDone: () => void }) {
  const { me } = useSession(), [doc, setDoc] = useState(line.document_id && line.document_status !== "retired" ? line.document_id : "");
  const covers = kind === "document";
  return <SignatureDialog open title={covers ? `${line.code}: name the SOP that covers it` : `${line.code}: does not apply`} meaning={covers ? "Approved: this document covers the required SOP" : "Approved: this does not apply to the company"}
    summary={<p><strong>{line.code} {line.title}</strong><br />The decision is not edited or deleted later. It can only be ended, with a reason and a signature.</p>} signerName={me.user.full_name} needsCode={me.signature_needs_code} blocked={covers && !doc}
    reasonLabel={covers ? "Why this document covers it" : "Why it does not apply"} onClose={onClose} onSign={async (x) => { await api.post(`/api/v1/sop/coverage/${line.id}/decisions`, { kind, document_id: covers ? doc : null, ...x }); onDone(); }}>
    {covers && <DocumentChoice label="Document" value={doc} first={line.document_id && doc ? { id: line.document_id, text: `${line.document_number} ${line.document_title}` } : null} onChange={setDoc} />}</SignatureDialog>;
}

export function EndDecision({ line, onClose, onDone }: { line: Line; onClose: () => void; onDone: () => void }) {
  const { me } = useSession();
  return <SignatureDialog open title={`${line.code}: end the decision`} meaning="Approved: the decision ends" signerName={me.user.full_name} needsCode={me.signature_needs_code} reasonLabel="Why it ends"
    summary={<p><strong>{line.code} {line.title}</strong><br />{line.decision_kind === "document" ? `${line.document_number ?? "The document"} no longer covers it.` : "It applies again, and counts in the percentage."} The ended decision stays in the history.</p>} onClose={onClose}
    onSign={async (x) => { await api.post(`/api/v1/sop/decisions/${line.decision_id}/end`, { ...x, row_version: line.decision_row_version }); onDone(); }} />;
}
