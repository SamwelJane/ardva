// The look of a company's workspace. A company chooses up to three colours and a font; every other shade is worked out
// here from those and set as CSS variables on the page (styles/app.css holds the platform's own values). The colours of a
// state (good, warning, failed, information) and of chart states are not in this list, so no company can change them.
//
// The choice arrives with the signed-in session, for that company only. Before sign-in and after sign-out the page has
// the platform's look. The sums are the same as in backend/app/domain/branding.py, which decides what may be saved.

export type Font = "system" | "arial" | "verdana" | "georgia";
export type Branding = { primary_colour: string | null; secondary_colour: string | null; accent_colour: string | null; font: Font; logo_file_id: string | null; icon_file_id: string | null };

export const PLATFORM = { primary: "#0057ff", secondary: "#0b0d12", accent: "#0057ff", chart: "#0057ff" };
export const PLAIN: Branding = { primary_colour: null, secondary_colour: null, accent_colour: null, font: "system", logo_file_id: null, icon_file_id: null };

/** chart: the first colour of a chart. Only these sets were checked, for colour-blind readers too, beside the second and
 *  third chart colours; with any other main colour the charts keep the platform's blue. */
export type Palette = { name: string; primary: string; secondary: string; accent: string; chart?: string };
export const PALETTES: Palette[] = [
  { name: "Electric blue", primary: "#0057ff", secondary: "#0b0d12", accent: "#0057ff", chart: "#0057ff" },
  { name: "Ocean", primary: "#0b5cad", secondary: "#0a1f33", accent: "#0b5cad", chart: "#0b5cad" },
  { name: "Navy", primary: "#142c46", secondary: "#142c46", accent: "#0b5cad" },
  { name: "Teal", primary: "#0f6b6b", secondary: "#0b2b2a", accent: "#0f6b6b" },
  { name: "Indigo", primary: "#4338ca", secondary: "#14123a", accent: "#4338ca", chart: "#4338ca" },
  { name: "Plum", primary: "#86198f", secondary: "#2a0f2e", accent: "#86198f", chart: "#86198f" },
  { name: "Graphite", primary: "#334155", secondary: "#0f172a", accent: "#0057ff" },
];
export const FONTS: { value: Font; label: string; stack: string }[] = [
  { value: "system", label: "System font (the clearest on each device)", stack: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif' },
  { value: "arial", label: "Arial", stack: "Arial, Helvetica, sans-serif" },
  { value: "verdana", label: "Verdana", stack: "Verdana, Geneva, sans-serif" },
  { value: "georgia", label: "Georgia", stack: 'Georgia, "Times New Roman", serif' },
];

const WHITE = "#ffffff", BLACK = "#000000", SUBTLE = "#f4f6fa", FAILURE = "#b42318";
const PRIMARY = 4.5, SECONDARY = 7, ACCENT = 3, TOO_RED = .11;
export const isColour = (v: string) => /^#[0-9a-f]{6}$/i.test(v);

const parts = (c: string) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
const linear = (c: string) => parts(c).map((n) => n / 255).map((n) => (n <= .04045 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4));

/** The WCAG contrast of two colours, 1 to 21. */
export function contrast(a: string, b: string): number {
  const [dark, light] = [a, b].map((c) => { const [r, g, bl] = linear(c); return .2126 * r + .7152 * g + .0722 * bl; }).sort((x, y) => x - y);
  return (light + .05) / (dark + .05);
}

/** How far apart two colours look: the distance in OKLab, 0 to about 1. */
export function difference(a: string, b: string): number {
  const lab = (c: string) => {
    const [r, g, bl] = linear(c);
    const x = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * bl), y = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * bl), z = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * bl);
    return [.2104542553 * x + .793617785 * y - .0040720468 * z, 1.9779984951 * x - 2.428592205 * y + .4505937099 * z, .0259040371 * x + .7827717662 * y - .808675766 * z];
  };
  const q = lab(b);
  return Math.sqrt(lab(a).reduce((sum, v, i) => sum + (v - q[i]) ** 2, 0));
}

/** Part of the way from one colour to another: 0 is the first, 1 the second. */
export const mix = (from: string, to: string, part: number) => {
  const q = parts(to);
  return `#${parts(from).map((v, i) => Math.round(v + (q[i] - v) * part).toString(16).padStart(2, "0")).join("")}`;
};
/** The first step towards `to` that can be read on `on`. */
const readable = (from: string, to: string, start: number, on: string, least: number) => {
  for (let part = start; part < 1; part += .04) if (contrast(mix(from, to, part), on) >= least) return mix(from, to, part);
  return to;
};

export type Check = { field: "primary_colour" | "secondary_colour" | "accent_colour"; what: string; ratio: number; least: number; ok: boolean; problem?: string };
/** Every pair of colours the screens depend on, with what was measured. */
export function checks(b: Pick<Branding, "primary_colour" | "secondary_colour" | "accent_colour">): Check[] {
  const p = b.primary_colour ?? PLATFORM.primary, s = b.secondary_colour ?? PLATFORM.secondary, a = b.accent_colour ?? b.primary_colour ?? PLATFORM.accent;
  const one = (field: Check["field"], what: string, x: string, y: string, least: number, problem: string): Check => {
    const ratio = contrast(x, y); return { field, what, ratio, least, ok: ratio >= least, problem: ratio >= least ? undefined : problem };
  };
  const out = [
    one("primary_colour", "White text on the main button", p, WHITE, PRIMARY, "Too light: white text on a button would be hard to read. Choose a darker colour."),
    one("primary_colour", "Links on a tinted part of the page", p, SUBTLE, PRIMARY, "Too light: links would be hard to read. Choose a darker colour."),
    one("secondary_colour", "White words in the menu", s, WHITE, SECONDARY, "Too light: the white words of the menu would be hard to read. Choose a darker colour."),
    one("accent_colour", "Marks and the chosen tab on white", a, WHITE, ACCENT, "Too light to be seen on a white page. Choose a darker colour."),
  ];
  if (difference(p, FAILURE) < TOO_RED) out[0] = { ...out[0], ok: false, problem: "Too close to the red that means failed or overdue. Use it for the menu or as the accent instead." };
  return out;
}

/** The CSS variables a company's choice sets. Nothing for what the company left to the platform. */
export function tokens(b: Branding | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  if (!b) return out;
  const p = b.primary_colour, s = b.secondary_colour, a = b.accent_colour ?? p;
  if (p) {
    const soft = readable(p, WHITE, .9, p, PRIMARY);
    Object.assign(out, { "--brand": p, "--brand-hover": mix(p, BLACK, .18), "--brand-soft": soft, "--link": p, "--focus": p });
    const chart = PALETTES.find((x) => x.primary === p.toLowerCase())?.chart;
    if (chart) out["--chart-1"] = chart;
  }
  if (a) out["--accent"] = a;
  if (s || p) {
    const nav = s ?? PLATFORM.secondary, raised = mix(nav, WHITE, .1);
    Object.assign(out, { "--nav": nav, "--nav-2": raised, "--nav-muted": readable(nav, WHITE, .72, raised, 6), "--nav-mark": readable(a ?? PLATFORM.accent, WHITE, 0, raised, 4) });
  }
  if (b.font !== "system") out["--font"] = FONTS.find((f) => f.value === b.font)?.stack ?? FONTS[0].stack;
  return out;
}

let set: string[] = [], ownIcon: string | null = null;
/** Puts a company's look on the whole page, or with null takes it off again. */
export function applyTheme(b: Branding | null | undefined): void {
  const root = document.documentElement.style, next = tokens(b);
  set.forEach((k) => root.removeProperty(k));
  Object.entries(next).forEach(([k, v]) => root.setProperty(k, v));
  set = Object.keys(next);
  const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (!icon) return;
  ownIcon ??= icon.href;  // the platform's, as the page came
  icon.href = b?.icon_file_id ? picture(b.icon_file_id) : ownIcon;
}
export const picture = (id: string) => `/api/v1/files/${id}`;
