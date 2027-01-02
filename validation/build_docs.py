#!/usr/bin/env python3
"""Builds the validation documents from the requirements register, the open items register and an OQ run.

  python3 validation/build_docs.py --run validation/oq/run-<date>/results.json --out docs/validation/generated

Writes (Markdown, and PDF/A for the two reports):
  requirements-and-risk.md     every numbered requirement with its risk ratings and the test depth they set
  traceability-matrix.md       requirement -> risk -> specification -> tests -> result
  part11-annex11-matrix.md     each Part 11 and Annex 11 clause -> the requirements and their results
  oq-report.md / .pdf          the operational qualification run: environment, suites, results, failures,
                               checks not executed, evidence hashes
  validation-summary.md / .pdf results, test deviations, open items, and the release decision for Ardva QA to sign

Risk (computer software assurance): the highest of patient safety, product quality and data integrity sets the
depth. High: scripted tests of the rule and its refusals, with evidence, plus independent review. Medium: automated
tests of the rule. Low: automated or unscripted testing.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEVEL = {"H": 3, "M": 2, "L": 1}
DEPTH = {"H": "Scripted tests of the rule and its refusals, with evidence; independent review",
         "M": "Automated tests of the rule", "L": "Automated or unscripted testing"}


def load_requirements() -> list[dict]:
    rows = list(csv.DictReader((ROOT / "validation/requirements.csv").open()))
    for r in rows:
        r["risk"] = max((r["patient_safety"], r["product_quality"], r["data_integrity"]), key=lambda x: LEVEL[x])
        r["depth"] = DEPTH[r["risk"]]
        r["refs"] = [t for t in r["tests"].split(";") if t]
    return rows


def tool_outcomes(run: dict | None = None) -> dict[str, tuple[str, str]]:
    """Evidence kept outside the OQ run: the DR rehearsal and the volume run."""
    out = {}
    dr = ROOT / "docs/validation/dr-rehearsal.txt"
    if dr.exists():
        out["tool:dr_rehearsal"] = ("passed" if "RESULT DR rehearsal passed" in dr.read_text() else "failed", "docs/validation/dr-rehearsal.txt")
    perf = ROOT / "docs/perf-results.json"
    if perf.exists():
        v = json.loads(perf.read_text()).get("verdicts", {})
        out["tool:perf_volumes"] = ("passed" if v and all(x["met"] for x in v.values()) else "failed", "docs/perf-results.json")
    out["tool:iq_check"] = ("not executed", "runs at installation and in CI")
    if run is not None:
        out["tool:oq_run"] = ("passed" if run["results"] and not any(r["outcome"] == "failed" for r in run["results"]) else "failed", "results.json")
    return out


def outcome_of(ref: str, results: list[dict], tools: dict) -> tuple[str, int]:
    if ref.startswith("ci:"):
        return "not executed", 0
    if ref.startswith("tool:"):
        o = tools.get(ref, ("not executed", ""))[0]
        return o, 1 if o != "not executed" else 0
    kind, _, name = ref.partition(":")
    if kind == "py":
        file, _, test = name.partition("::")
        hits = [r for r in results if r["id"].startswith(f"py:{file}::{test}")] if test else [r for r in results if r["id"].startswith(f"py:{file}::")]
    else:
        hits = [r for r in results if r["id"] == f"{kind}:{name}"]
    if not hits:
        return "not executed", 0
    if any(h["outcome"] == "failed" for h in hits):
        return "failed", len(hits)
    if all(h["outcome"] == "not executed" for h in hits):
        return "not executed", 0
    return "passed", sum(h["outcome"] == "passed" for h in hits)


def requirement_outcome(refs: list[str], results: list[dict], tools: dict) -> tuple[str, list[tuple[str, str, int]]]:
    per = [(ref, *outcome_of(ref, results, tools)) for ref in refs]
    states = {o for _, o, _ in per}
    if "failed" in states:
        return "failed", per
    if states == {"passed"}:
        return "passed", per
    if "passed" in states:
        return "passed, part in CI", per
    return "not executed", per


def clauses(text: str) -> list[str]:
    found = []
    for m in re.finditer(r"Part 11 §\s*([\d.]+(?:\([a-z0-9]+\))?)", text):
        found.append(f"21 CFR Part 11 §{m[1]}")
    for m in re.finditer(r"Annex 11 §\s*([\d.]+)", text):
        found.append(f"EU GMP Annex 11 §{m[1]}")
    for m in re.finditer(r"(?:;|,)\s*§\s*([\d.]+(?:\([a-z0-9]+\))?)", text):
        if "Part 11" in text and m[1].startswith("11."):
            found.append(f"21 CFR Part 11 §{m[1]}")
    return list(dict.fromkeys(found))


def md_table(head: list[str], rows: list[list]) -> str:
    def cell(v):
        return str(v).replace("|", "/").replace("\n", " ")
    return "\n".join(["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
                     + ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]) + "\n"


def pdf(title: str, number: str, blocks: list[tuple[str, object]], signers: list[str]) -> bytes:
    sys.path.insert(0, str(ROOT / "backend"))
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.output.pdfa import to_pdfa
    from app.output.render import FONT, _styles

    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"{number} {title}", author="Ardva Solutions", creator="Ardva Solutions validation", initialFontName=FONT)
    story: list = [Paragraph(title, st["title"]), Paragraph(number, st["centre"]), Spacer(1, 8)]
    grid = [("FONTNAME", (0, 0), (-1, -1), FONT), ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE"))]
    from xml.sax.saxutils import escape
    for kind, value in blocks:
        if kind == "h":
            story += [Spacer(1, 6), Paragraph(escape(str(value)), st["h2"]), Spacer(1, 3)]
        elif kind == "p":
            story.append(Paragraph(escape(str(value)), st["small"]))
        elif kind == "t":
            head, rows, widths = value
            data = [[Paragraph(escape(str(c)), st["small"]) for c in head]] + [[Paragraph(escape(str(c)), st["small"]) for c in r] for r in rows]
            t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
            t.setStyle(TableStyle(grid))
            story.append(t)
    story += [Spacer(1, 10), Paragraph("Approval", st["h2"]), Spacer(1, 4)]
    sig = Table([["Role", "Name", "Signature", "Date"]] + [[s, "", "", ""] for s in signers], colWidths=[45 * mm, 45 * mm, 50 * mm, 34 * mm],
                rowHeights=[None] + [14 * mm] * len(signers))
    sig.setStyle(TableStyle(grid))
    story.append(sig)
    doc.build(story)
    return to_pdfa(buf.getvalue())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", default="1.5.0-p4")
    a = ap.parse_args()
    run = json.loads(Path(a.run).read_text())
    results = run["results"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    reqs = load_requirements()
    tools = tool_outcomes(run)
    items = list(csv.DictReader((ROOT / "validation/open-items.csv").open()))
    for r in reqs:
        r["outcome"], r["per"] = requirement_outcome(r["refs"], results, tools)
    stamp = run["run_at"][:10]

    # register
    (out / "requirements-and-risk.md").write_text(
        "# User requirements and risk assessment\n\n"
        "Written from the prototype and the regulations it meets. Ratings are proposed by the build team and reviewed by the "
        "validation lead and the GMP expert; the highest of the three sets the test depth.\n\n"
        + md_table(["Id", "Module", "Requirement", "Patient safety", "Product quality", "Data integrity", "Risk", "Test depth"],
                   [[r["id"], r["module"], r["requirement"], r["patient_safety"], r["product_quality"], r["data_integrity"], r["risk"], r["depth"]]
                    for r in reqs]))

    # traceability
    (out / "traceability-matrix.md").write_text(
        f"# Traceability matrix\n\nOQ run of {run['run_at']} (commit {run['commit']}). Requirement → risk → specification → tests → result.\n\n"
        + md_table(["Id", "Requirement", "Risk", "Specification", "Tests (checks passed)", "Result"],
                   [[r["id"], r["requirement"], r["risk"], r["specification"], "; ".join(f"{ref} ({o}{', ' + str(n) if n else ''})" for ref, o, n in r["per"]),
                     r["outcome"]] for r in reqs]))

    # Part 11 / Annex 11
    by_clause: dict[str, list[dict]] = defaultdict(list)
    for r in reqs:
        for c in clauses(r["clause"]):
            by_clause[c].append(r)

    def key(c: str):
        return (0 if c.startswith("21") else 1, [int(x) if x.isdigit() else x for x in re.findall(r"\d+|[a-z]", c.split("§")[1])])
    (out / "part11-annex11-matrix.md").write_text(
        "# 21 CFR Part 11 and EU GMP Annex 11 matrix\n\nEach clause the requirements cite, with the requirements that meet it and their result in the "
        f"OQ run of {stamp}. Clauses not listed are covered by procedures (Ardva QMS and the client's) rather than by the system.\n\n"
        + md_table(["Clause", "Requirements", "Results"],
                   [[c, ", ".join(r["id"] for r in rs), ", ".join(sorted({r["outcome"] for r in rs}))] for c, rs in sorted(by_clause.items(), key=lambda kv: key(kv[0]))]))

    # OQ report
    outcomes = Counter(r["outcome"] for r in results)
    failed = [r for r in results if r["outcome"] == "failed"]
    not_run = [r for r in results if r["outcome"] == "not executed"]
    req_out = Counter(r["outcome"] for r in reqs)
    per_module: dict[str, Counter] = defaultdict(Counter)
    for r in reqs:
        per_module[r["module"]][r["outcome"]] += 1
    oq_number = f"OQ-{stamp.replace('-', '')}"
    suite_rows = [[k, v.get("checks", ""), v.get("exit", "")] for k, v in run["suites"].items()]
    lines = [f"# Operational qualification report {oq_number}", "",
             f"System: Ardva Solutions {a.version}. Run {run['run_at']} by {run['run_by']} on {run['host']} ({run['platform']}, Python {run['python']}); "
             f"commit {run['commit']}.", "",
             "## Suites", md_table(["Suite", "Checks", "Exit code"], suite_rows),
             "## Results", f"{len(results)} checks: {outcomes['passed']} passed, {outcomes['failed']} failed, {outcomes['not executed']} not executed.", "",
             f"{len(reqs)} requirements: " + ", ".join(f"{n} {k}" for k, n in req_out.most_common()) + ".", "",
             md_table(["Module", "Passed", "Passed, part in CI", "Not executed", "Failed"],
                      [[m, c["passed"], c["passed, part in CI"], c["not executed"], c["failed"]] for m, c in sorted(per_module.items())]),
             "## Failed checks", md_table(["Test", "Check", "Detail"], [[f["id"], f["check"], f["detail"]] for f in failed]) if failed else "None.\n",
             "## Checks not executed", md_table(["Test", "Reason"], [[f["id"], f["detail"]] for f in not_run]) if not_run else "None.\n",
             "## Evidence", f"{len(run['evidence_sha256'])} files kept with the run; SHA-256 of each in results.json "
             f"(SHA-256 of results.json: {hashlib.sha256(Path(a.run).read_bytes()).hexdigest()}).", ""]
    (out / "oq-report.md").write_text("\n".join(lines))
    (out / "oq-report.pdf").write_bytes(pdf(
        "Operational qualification report", oq_number,
        [("p", f"Ardva Solutions {a.version}. Run {run['run_at']} by {run['run_by']} on {run['host']}; commit {run['commit']}."),
         ("h", "Results"), ("p", f"{len(results)} checks: {outcomes['passed']} passed, {outcomes['failed']} failed, {outcomes['not executed']} not executed. "
                                 f"{len(reqs)} requirements: " + ", ".join(f"{n} {k}" for k, n in req_out.most_common()) + "."),
         ("t", (["Module", "Passed", "Part in CI", "Not executed", "Failed"],
                [[m, c["passed"], c["passed, part in CI"], c["not executed"], c["failed"]] for m, c in sorted(per_module.items())], [64, 26, 28, 30, 26])),
         ("h", "Failed checks"), *([("t", (["Test", "Check", "Detail"], [[f["id"], f["check"], f["detail"]] for f in failed], [50, 70, 54]))] if failed else [("p", "None.")]),
         ("h", "Checks not executed"), *([("t", (["Test", "Reason"], [[f["id"], f["detail"]] for f in not_run], [70, 104]))] if not_run else [("p", "None.")])],
        ["Executed by (Ardva QA)", "Reviewed by (validation lead)"]))

    # validation summary
    open_items = [i for i in items if i["status"] != "Closed"]
    deviations = [[f"VD-{n:03d}", f["id"], f["check"], "Open"] for n, f in enumerate(failed, 1)]
    ready = not failed and not open_items
    decision = ("Ready for release: every requirement passed and no item is open." if ready else
                f"Not ready for release: {len(failed)} failed check(s) and {len(open_items)} open item(s) remain. "
                "The release decision is Ardva QA's, recorded with the signatures below.")
    vs_number = f"VSR-{stamp.replace('-', '')}"
    summary = [f"# Validation summary report {vs_number}", "",
               f"Ardva Solutions {a.version}, a configurable product (GAMP 5 category 4) with custom parts (category 5), validated with risk-based "
               "computer software assurance. Requirements: validation/requirements.csv; risk and depth: requirements-and-risk.md; "
               f"results: {oq_number}; traceability: traceability-matrix.md; Part 11 and Annex 11: part11-annex11-matrix.md.", "",
               "## Results", f"{len(reqs)} requirements: " + ", ".join(f"{n} {k}" for k, n in req_out.most_common()) + ".", "",
               "## Test deviations", md_table(["Id", "Test", "Check", "Status"], deviations) if deviations else "None.\n",
               "## Open items", md_table(["Id", "Item", "Kind", "Status", "Owner"], [[i["id"], i["item"], i["kind"], i["status"], i["owner"]] for i in open_items])
               if open_items else "None.\n",
               "## Decision", decision, ""]
    (out / "validation-summary.md").write_text("\n".join(summary))
    (out / "validation-summary.pdf").write_bytes(pdf(
        "Validation summary report", vs_number,
        [("p", summary[2]), ("h", "Results"), ("p", summary[5]),
         ("h", "Test deviations"), *([("t", (["Id", "Test", "Check", "Status"], deviations, [20, 50, 84, 20]))] if deviations else [("p", "None.")]),
         ("h", "Open items"), ("t", (["Id", "Item", "Kind", "Status", "Owner"], [[i["id"], i["item"], i["kind"], i["status"], i["owner"]] for i in open_items],
                                     [16, 80, 28, 20, 30])),
         ("h", "Decision"), ("p", decision)],
        ["Validation lead", "GMP expert", "Ardva QA (release decision)"]))
    print(f"{len(reqs)} requirements: {dict(req_out)}; open items {len(open_items)}; written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
