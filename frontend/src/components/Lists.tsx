// Small lists inside a form: rows that are added, moved and taken out. Used by the settings and the designers.
import React from "react";
import { Icon } from "./icons";
import { Button, Checkbox } from "./ui";

export const moved = <T,>(a: T[], from: number, to: number) => { const b = [...a]; const [x] = b.splice(from, 1); b.splice(to, 0, x); return b; };

/** A list of words in a table cell: the first few, and the rest when asked for. */
export function Some({ words, most = 3 }: { words: string[]; most?: number }) {
  if (words.length === 0) return <>—</>;
  if (words.length <= most + 1) return <>{words.join(", ")}</>;
  return <details className="some"><summary><span>{words.slice(0, most).join(", ")}</span> <span className="some-more">and {words.length - most} more</span></summary>{words.slice(most).join(", ")}</details>;
}

export function Rows<T>({ rows, onChange, make, add, name, children, max = 60, min = 0 }: { rows: T[]; onChange: (r: T[]) => void; make: () => T; add: string; name: (r: T, i: number) => string; children: (r: T, set: (p: Partial<T>) => void, i: number) => React.ReactNode; max?: number; min?: number }) {
  return <div className="edit-rows">{rows.map((r, i) => <fieldset key={i} className="edit-row"><legend>{name(r, i)}</legend>
      <div className="edit-row-tools"><button type="button" className="icon-btn" aria-label={`Move ${name(r, i)} up`} disabled={i === 0} onClick={() => onChange(moved(rows, i, i - 1))}><Icon name="up" size={16} /></button>
        <button type="button" className="icon-btn" aria-label={`Move ${name(r, i)} down`} disabled={i === rows.length - 1} onClick={() => onChange(moved(rows, i, i + 1))}><Icon name="down" size={16} /></button>
        <button type="button" className="icon-btn" aria-label={`Take out ${name(r, i)}`} disabled={rows.length <= min} onClick={() => onChange(rows.filter((_, j) => j !== i))}><Icon name="close" size={16} /></button></div>
      {children(r, (p) => onChange(rows.map((x, j) => (j === i ? { ...x, ...p } : x))), i)}</fieldset>)}
    {rows.length < max && <Button icon="plus" onClick={() => onChange([...rows, make()])}>{add}</Button>}</div>;
}

export function Choices({ label, value, options, onChange, none }: { label: string; value: string[]; options: { value: string; label: string }[]; onChange: (v: string[]) => void; none?: string }) {
  return <fieldset className="choices"><legend>{label}</legend>{none && value.length === 0 && <p className="hint">{none}</p>}<div>{options.map((o) => <Checkbox key={o.value} label={o.label} checked={value.includes(o.value)} onChange={(on) => onChange(on ? [...value, o.value] : value.filter((x) => x !== o.value))} />)}</div></fieldset>;
}
