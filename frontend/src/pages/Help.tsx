// Help: how to read the screens. It describes what the system does; the company's own procedures come first.
import { Chip, PageHeader } from "../components/ui";
import { DOC_STATUS, DOC_STEPS } from "../lib/docStatus";
import { useCan, useSession } from "../lib/session";
import { Link } from "../lib/router";

export function Help() {
  const { me } = useSession();
  const can = useCan();
  const docs = me.modules.some((m) => m.code === "documents");
  return (
    <>
      <PageHeader title="Help" intro="How to find your way and read the screens. Your company's own procedures come first." />
      <div className="help-grid">
        <section className="card"><h2>Finding your way</h2><ul>
          <li>The box at the top finds a document by its number, title or department, and any screen by its name. Press <kbd>/</kbd> to go to it.</li>
          <li><Link to="/tasks">My tasks</Link> lists everything that waits for you, overdue first. The bell shows what is overdue, due this week or returned to you.</li>
          <li>The line above each page shows where you are. Each part takes you back a level.</li>
          <li>The button at the foot of the menu shows it as icons only.</li></ul></section>
        {docs && <section className="card"><h2>What the document states mean</h2><dl className="legend-list">{Object.entries(DOC_STATUS).filter(([k]) => k !== "new").map(([k, s]) => (
          <div key={k}><dt><Chip tone={s.tone} icon={s.icon}>{s.text}</Chip></dt><dd>{s.meaning}</dd></div>))}</dl></section>}
        {docs && <section className="card"><h2>From draft to effective</h2><ol>{DOC_STEPS.map((s) => <li key={s.status}><strong>{s.label}</strong> by {s.role}.</li>)}</ol>
          <p>Each step is signed by a different person, and nobody signs their own version. A version sent back becomes a draft again, with the reason shown to its author.</p></section>}
        <section className="card"><h2>Electronic signatures</h2><p>A signature needs your password every time{me.signature_needs_code ? " and the code from your authenticator app" : ""}. It is as binding as your signature on paper. If the system says nothing was signed, nothing was recorded. Never use another person's account.</p></section>
        <section className="card"><h2>When you need someone</h2><p>Your company administrator unlocks accounts and gives access. Quality assurance answers questions about procedures and records.</p>
          {can("support.grant") && <p>To let Ardva look at a problem, open <Link to="/admin/support">Support access</Link>.</p>}</section>
      </div>
    </>
  );
}
