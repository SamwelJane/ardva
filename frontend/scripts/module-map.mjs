// Writes docs/modules.md from src/lib/modules.ts: every module and sub-module of
// the design, and the screens that carry each one (or "No screen yet").
// Run from frontend/: node --experimental-strip-types scripts/module-map.mjs ../docs/modules.md
import { writeFileSync } from "node:fs";
const { MODULES } = await import("../src/lib/modules.ts");
const out = process.argv[2] ?? "../docs/modules.md";
const nameOf = Object.fromEntries(MODULES.map((m) => [m.code, m.name]));
const lines = ["# Modules and sub-modules", "",
  "How Ardva Solutions is classified, generated from `frontend/src/lib/modules.ts` (the list the sidebar is made from).",
  "Seven modules, in this order, each with the numbered sub-modules of the approved design. The platform foundation",
  "(sign-in, users and roles, signatures, audit trail, company set-up) is part of the system, not a module: it sits",
  "under Administration and Audit trail in the menu.", "",
  "A screen whose records belong to another module needs that module on too; if the module it is listed in is off,",
  "it appears under its own module (Other screens).", ""];
let total = 0, covered = 0;
for (const m of MODULES) {
  const screens = m.groups.flatMap((g) => g.screens.map((s) => ({ ...s, group: g.label })));
  lines.push(`## ${m.no}. ${m.name}`, "", m.summary, "", "| Sub-module | Menu group: screen |", "| --- | --- |");
  for (const sub of m.subs) {
    total++;
    const here = MODULES.flatMap((mm) => mm.groups.flatMap((g) => g.screens.filter((s) => s.subs.includes(sub.no))
      .map((s) => `${g.label}: ${s.label}${s.data && s.data !== mm.code ? ` (records in ${nameOf[s.data]})` : ""}`)));
    if (here.length) covered++;
    lines.push(`| ${sub.no} ${sub.name} | ${here.length ? here.join("; ") : "No screen yet"} |`);
  }
  lines.push("", `Menu: ${m.groups.map((g) => `**${g.label}** (${g.screens.map((s) => s.label).join(", ")})`).join("; ")}.`, "");
}
lines.splice(10, 0, `Sub-modules with a screen: ${covered} of ${total}. The others are listed as "No screen yet" below.`, "");
writeFileSync(out, lines.join("\n"));
console.log(`${covered} of ${total} sub-modules have a screen -> ${out}`);
