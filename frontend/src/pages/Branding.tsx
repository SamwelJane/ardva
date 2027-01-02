// The look of the company's workspace: main, menu and accent colour, font, logo and browser icon. What is chosen shows
// at once in the preview and nowhere else until it is saved. The colours of a state are shown too, to make plain that
// they stay. The identity on controlled documents is another thing, changed under signature (Company identity).
import { PlatformLogo } from "../components/Brand";
import { type CSSProperties, useEffect, useId, useState } from "react";
import { api } from "../api/client";
import { UploadField } from "../components/Files";
import { Icon } from "../components/icons";
import { ReasonDialog } from "../components/ReasonDialog";
import { Banner, Button, Chip, ErrorBanner, Loading, PageHeader, SelectField } from "../components/ui";
import { Link } from "../lib/router";
import { useSession } from "../lib/session";
import { type Branding, type Check, checks, FONTS, type Font, isColour, type Palette, PALETTES, picture, PLAIN, PLATFORM, tokens } from "../lib/theme";
import { formatDateTime, useApi } from "../lib/useApi";

type Saved = Branding & { row_version: number; updated_at: string | null; updated_by_name: string | null };
type Colours = "primary_colour" | "secondary_colour" | "accent_colour";
const COLOURS: { key: Colours; label: string; hint: string; own: string }[] = [
  { key: "primary_colour", label: "Main colour", hint: "Main buttons, links, the chosen item and the focus ring.", own: PLATFORM.primary },
  { key: "secondary_colour", label: "Menu colour", hint: "The menu at the side. Dark, because its words are white.", own: PLATFORM.secondary },
  { key: "accent_colour", label: "Accent colour", hint: "The line under the open tab and small marks.", own: PLATFORM.accent },
];
/** What a colour is when the company left it open: the platform's, and for the accent the company's own main colour. */
const ownOf = (key: Colours, b: Pick<Branding, Colours>) => (key === "accent_colour" && b.primary_colour ? b.primary_colour : COLOURS.find((c) => c.key === key)?.own ?? PLATFORM.primary);
const KEYS = Object.keys(PLAIN) as (keyof Branding)[];
const look = (b: Branding): Branding => Object.fromEntries(KEYS.map((k) => [k, b[k]])) as Branding;
const same = (a: Branding, b: Branding) => KEYS.every((k) => (a[k] ?? "") === (b[k] ?? ""));
const ofPalette = (p: Palette): Record<Colours, string | null> => p === PALETTES[0]
  ? { primary_colour: null, secondary_colour: null, accent_colour: null } : { primary_colour: p.primary, secondary_colour: p.secondary, accent_colour: p.accent };

export function BrandingPage() {
  const { me, reload } = useSession();
  const saved = useApi<Saved>("/api/v1/branding");
  const [draft, setDraft] = useState<Branding | null>(null);
  const [ask, setAsk] = useState<"save" | "reset" | null>(null);
  const [done, setDone] = useState("");
  useEffect(() => { if (saved.data) setDraft(look(saved.data)); }, [saved.data]);

  if (!draft || !saved.data) return <><PageHeader title="Branding" /><ErrorBanner error={saved.error} />{!saved.error && <Loading />}</>;
  const now = saved.data, change = (part: Partial<Branding>) => { setDone(""); setDraft({ ...draft, ...part }); };
  const typed = COLOURS.every((c) => !draft[c.key] || isColour(draft[c.key] as string));
  const found = typed ? checks(draft) : [], bad = found.filter((c) => !c.ok);
  const changed = !same(draft, now), plain = same(now, PLAIN);
  const send = async (values: Branding, reason: string, said: string) => {
    await api.put("/api/v1/branding", { ...values, row_version: now.row_version, reason });
    setAsk(null);
    await Promise.all([saved.reload(), reload()]);  // the session carries the look: the whole page takes it
    setDone(said);
  };
  return <>
    <PageHeader title="Branding" intro={`How the workspace looks for everybody at ${me.tenant.name}. No other company sees it.`}
      status={now.updated_at ? <p className="hint page-status">Last changed {formatDateTime(now.updated_at, me.tenant.time_zone)} by {now.updated_by_name}.</p> : <p className="hint page-status">The platform's own look is in use.</p>}
      actions={<Button onClick={() => setAsk("reset")} disabled={plain}>Restore the default look</Button>} />
    {done && <Banner tone="success">{done}</Banner>}
    <Banner>Controlled documents and printed records do not change with this page. Their name and logo are part of the <Link to="/admin/company">company identity</Link>, which is changed under signature.</Banner>
    <div className="brand-split">
      <div>
        <section className="card"><h2>Colours</h2>
          <Palettes draft={draft} onChoose={(p) => change(ofPalette(p))} />
          <h3>Or your own colours</h3>
          <div className="form-grid">{COLOURS.map((c) => <ColourField key={c.key} label={c.label} hint={c.hint} own={ownOf(c.key, draft)} value={draft[c.key]} onChange={(v) => change({ [c.key]: v })} error={bad.find((x) => x.field === c.key)?.problem} />)}</div>
          {typed && <Contrast rows={found} />}
        </section>
        <section className="card"><h2>Font</h2>
          <SelectField label="Font of the screens" value={draft.font} onChange={(v) => change({ font: v as Font })} options={FONTS} hint="Only fonts that are already on every device, so nothing is fetched from outside." /></section>
        <section className="card"><h2>Logo and browser icon</h2>
          <Picture label="Logo" hint="PNG or JPEG, up to 512 KB. Shown 32 pixels high at the top of every page." id={draft.logo_file_id} onChange={(v) => change({ logo_file_id: v })} />
          <Picture label="Browser icon" hint="A square PNG or JPEG, up to 128 KB. Shown on the browser tab." id={draft.icon_file_id} onChange={(v) => change({ icon_file_id: v })} /></section>
      </div>
      <Preview draft={typed ? draft : { ...draft, primary_colour: null, secondary_colour: null, accent_colour: null }} name={me.tenant.name} />
    </div>
    <div className="save-bar" role="group" aria-label="Save the branding">
      <span className="hint" role="status">{!typed ? "A colour is not complete." : bad.length ? `${new Set(bad.map((b) => b.field)).size === 1 ? "One colour" : "Some colours"} cannot be used yet.` : changed ? "You have changes that are not saved." : "Nothing to save."}</span>
      <Button onClick={() => { setDone(""); setDraft(look(now)); }} disabled={!changed}>Undo my changes</Button>
      <Button variant="primary" onClick={() => setAsk("save")} disabled={!changed || !typed || bad.length > 0}>Save branding</Button>
    </div>
    <ReasonDialog open={ask === "save"} title="Save the branding" onClose={() => setAsk(null)} onConfirm={(r) => send(draft, r, "Branding saved. Everybody in the company sees it the next time they open a page.")}>
      <p>The new look is for everybody in {me.tenant.name}.</p></ReasonDialog>
    <ReasonDialog open={ask === "reset"} title="Restore the default look" action="Restore" onClose={() => setAsk(null)} onConfirm={(r) => send(PLAIN, r, "The platform's own look is back.")}>
      <p>Colours, font, logo and browser icon go back to the platform's own. The pictures stay in the file store and the change in the audit trail.</p></ReasonDialog>
  </>;
}

function Palettes({ draft, onChoose }: { draft: Branding; onChoose: (p: Palette) => void }) {
  const name = useId(), on = (p: Palette) => { const o = ofPalette(p); return COLOURS.every((c) => (draft[c.key] ?? ownOf(c.key, draft)) === (o[c.key] ?? ownOf(c.key, o))); };
  return <fieldset className="palettes"><legend>Ready-made sets, all checked</legend>
    {PALETTES.map((p) => <label key={p.name} className="palette"><input type="radio" name={name} checked={on(p)} onChange={() => onChoose(p)} />
      <span className="palette-dots" aria-hidden="true">{[p.primary, p.secondary, p.accent].map((c, i) => <span key={i} style={{ background: c }} />)}</span>
      <span>{p.name}{p === PALETTES[0] && <span className="hint"> (default)</span>}</span></label>)}</fieldset>;
}

function ColourField({ label, hint, own, value, onChange, error }: { label: string; hint: string; own: string; value: string | null; onChange: (v: string | null) => void; error?: string }) {
  const id = useId(), shown = value ?? own, whole = isColour(shown), wrong = whole ? error : "Write # and six figures or letters a to f, for example #0057ff.";
  const take = (v: string) => { const t = v.trim().toLowerCase(); onChange(t === "" || t === own ? null : t.startsWith("#") ? t : `#${t}`); };
  return <div className={`field${wrong ? " field-error" : ""}`}>
    <label htmlFor={id}>{label}</label>
    <div className="colour-input"><input type="color" aria-label={`${label}: choose`} value={whole ? shown : own} onChange={(e) => take(e.target.value)} />
      <input id={id} type="text" value={shown} maxLength={7} spellCheck={false} autoComplete="off" aria-invalid={wrong ? true : undefined} aria-describedby={`${id}-hint${wrong ? ` ${id}-error` : ""}`} onChange={(e) => take(e.target.value)} /></div>
    <p className="hint" id={`${id}-hint`}>{hint}</p>
    {wrong && <p className="error-text" id={`${id}-error`} role="alert">{wrong}</p>}
  </div>;
}

function Contrast({ rows }: { rows: Check[] }) {
  return <div className="contrast"><h3>Can it be read?</h3>
    <table className="table"><thead><tr><th scope="col">Where</th><th scope="col" className="num">Contrast</th><th scope="col" className="num">Needed</th><th scope="col">Result</th></tr></thead>
      <tbody>{rows.map((c) => <tr key={c.what}><td>{c.what}</td><td className="num">{c.ratio.toFixed(1)} : 1</td><td className="num">{c.least} : 1</td>
        <td>{c.ok ? <Chip tone="good" icon="check">Good</Chip> : <Chip tone="bad" icon="ban">{c.ratio < c.least ? "Too low" : "Too red"}</Chip>}</td></tr>)}</tbody></table></div>;
}

function Picture({ label, hint, id, onChange }: { label: string; hint: string; id: string | null; onChange: (id: string | null) => void }) {
  return <div className="brand-picture">
    {id && <div className="file-chosen"><img src={picture(id)} alt={`${label} chosen`} /><span /><Button onClick={() => onChange(null)}>Remove</Button></div>}
    <UploadField label={id ? `${label}: choose another` : label} hint={hint} accept="image/png,image/jpeg" value="" onChange={(v) => { if (v) onChange(v); }} />
  </div>;
}

/** The parts of a page that take the colours, and the ones that never do. A picture of the look: nothing in it works. */
function Preview({ draft, name }: { draft: Branding; name: string }) {
  const style = { ...tokens({ ...PLAIN, primary_colour: PLATFORM.primary, secondary_colour: PLATFORM.secondary }), "--font": FONTS[0].stack, ...tokens(draft) } as CSSProperties;
  return <section className="brand-preview" aria-labelledby="preview-title"><h2 id="preview-title">Preview</h2>
    <div className="pv" style={style} role="img" aria-label={`The top bar, menu, buttons, a link, a tab and a chart of ${name} in the chosen look, above the state colours, which stay the same.`}>
      <div className="pv-in" aria-hidden="true">
        <div className="pv-top">{draft.logo_file_id ? <img className="brand-logo" src={picture(draft.logo_file_id)} alt="" /> : <PlatformLogo alt="" />}<span className="hint">{name}</span></div>
        <div className="pv-body">
          <div className="pv-nav"><span>Home</span><span className="on">Deviations</span><span>CAPA</span><span>Change control</span></div>
          <div className="pv-page"><strong className="pv-title">Deviations</strong>
            <div className="pv-tabs"><span className="on">Open</span><span>Closed</span></div>
            <p>A record number is a <span className="pv-link">link to the record</span>.</p>
            <div className="pv-row"><span className="btn btn-primary">Save</span><span className="btn btn-secondary">Cancel</span></div>
            <div className="pv-bars">{[46, 70, 54, 88, 62, 78].map((h, i) => <span key={i} style={{ height: `${h}%` }} />)}</div>
          </div>
        </div>
        <div className="pv-states"><span className="hint">Always the same:</span><Chip tone="good" icon="check">Effective</Chip><Chip tone="warn" icon="clock">Due soon</Chip><Chip tone="bad" icon="alert">Overdue</Chip><Chip tone="info" icon="info">In review</Chip></div>
      </div>
    </div>
    <p className="hint"><Icon name="info" size={14} /> An example with made-up words. It changes as you choose; the rest of the system changes when you save.</p></section>;
}
