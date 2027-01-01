// What a company says about a logbook format beside the page itself: whose it is, the procedure above it, why it changes.
import type { Department, DocumentRow } from "../api/types";
import type { Rec } from "../pages/qualitySpecs";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";
import { Checkbox, SelectField, TextArea, TextField } from "./ui";

export type Details = { department_id: string; governing_document_id: string; form_no: string; verify_all: boolean; change_reason: string; quality_change_id: string };
export const NO_DETAILS: Details = { department_id: "", governing_document_id: "", form_no: "", verify_all: false, change_reason: "", quality_change_id: "" };
export const sendDetails = (d: Details) => ({ department_id: d.department_id || null, governing_document_id: d.governing_document_id || null, form_no: d.form_no.trim() || null, verify_all: d.verify_all,
  change_reason: d.change_reason.trim() || null, quality_change_id: d.quality_change_id || null });

export function FormatDetails({ value: d, onChange, reasonNeeded, reasonHint }: { value: Details; onChange: (d: Details) => void; reasonNeeded?: boolean; reasonHint?: string }) {
  const { me } = useSession();
  const quality = me.modules.some((m) => m.code === "quality") && me.permissions.includes("quality.read");
  const departments = useApi<Department[]>("/api/v1/departments");
  const sops = useApi<DocumentRow[]>("/api/v1/documents?state=effective&limit=200");
  const changes = useApi<Rec[]>(quality ? "/api/v1/quality/changes?open_only=true" : null);
  const set = (p: Partial<Details>) => onChange({ ...d, ...p });
  return <>
    <SelectField label="Department" value={d.department_id} onChange={(v) => set({ department_id: v })} options={[{ value: "", label: "The whole company" }, ...(departments.data ?? []).filter((x) => x.active || x.id === d.department_id).map((x) => ({ value: x.id, label: x.site_name ? `${x.name} (${x.site_name})` : x.name }))]} />
    <SelectField find label="Procedure it belongs to" hint="The format number can carry its number. When the procedure is revised, this format is listed for review." value={d.governing_document_id} onChange={(v) => set({ governing_document_id: v })}
                 options={[{ value: "", label: "No procedure" }, ...(sops.data ?? []).map((x) => ({ value: x.id, label: `${x.number} ${x.title}` }))]} />
    <TextField label="Form number" hint="Only when your numbering pattern uses one. Leave empty to take the next." value={d.form_no} maxLength={20} onChange={(v) => set({ form_no: v })} />
    <Checkbox label="Every entry is verified by a second person" checked={d.verify_all} onChange={(v) => set({ verify_all: v })} hint="Otherwise only entries with a critical column or a value outside its limits are." />
    <TextArea label={reasonNeeded ? "Why the format changes" : "Why it is made"} value={d.change_reason} maxLength={2000} onChange={(v) => set({ change_reason: v })} hint={reasonHint} />
    {quality && <SelectField find label="Change control" value={d.quality_change_id} onChange={(v) => set({ quality_change_id: v })} options={[{ value: "", label: "None" }, ...(changes.data ?? []).map((c) => ({ value: String(c.id), label: `${c.number} ${c.title ?? ""}` }))]} />}
  </>;
}
