import { useState } from "react";
import { Link } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon } from "../../components/Icon";
import { Alert, Empty, Spinner } from "../../components/ui";
import { fullDate } from "../../lib/format";
import { isOpen, scoreRatio, scoreTone, useStudent } from "../../lib/student";
import type { MyResult, StudentAssignment } from "../../lib/types";

export function RepoBadge({ a }: { a: StudentAssignment }) {
  const r = a.repo;
  if (!r) return <span className="badge">repository coming</span>;
  switch (r.state) {
    case "invited": return <span className="badge badge-gold badge-dot">invitation waiting</span>;
    case "active": return <span className="badge badge-ok badge-dot">ready</span>;
    case "locked": return <span className="badge badge-lapis badge-dot">submitted · read-only</span>;
    case "no-github": return <span className="badge badge-warn badge-dot">GitHub username missing</span>;
    case "error": return <span className="badge badge-ko badge-dot">being fixed by staff</span>;
    default: return <span className="badge">repository coming</span>;
  }
}

export function ScoreBadge({ r }: { r: MyResult }) {
  return <span className={`badge badge-${scoreTone(scoreRatio(r.status, r.score))}`} title="Latest test run">{r.score ?? r.status}</span>;
}

export function AssignmentCard({ a, result }: { a: StudentAssignment; result?: MyResult }) {
  return (
    <Link to={`/assignments/${a.slug}`} className="card a-card framed">
      <div className="row"><RepoBadge a={a} /><div className="grow" /><Countdown due={a.due_at} locked={!!a.locked_at} /></div>
      <div>
        <h3>{a.title}</h3>
        {a.summary && <p className="mute small" style={{ marginTop: 6 }}>{a.summary}</p>}
      </div>
      <div className="row small mute">
        <Icon name="hourglass" size={14} /> <span className="grow">{fullDate(a.due_at)}</span>
        {result && <ScoreBadge r={result} />}
      </div>
    </Link>
  );
}

export default function MyAssignments() {
  const { assignments, results, githubLogin, error } = useStudent();
  const [tab, setTab] = useState<"open" | "closed">("open");
  const open = assignments?.filter((a) => isOpen(a)) ?? [];
  const closed = assignments?.filter((a) => !isOpen(a)).reverse() ?? [];
  const shown = tab === "open" ? open : closed;
  const score = (a: StudentAssignment) => results?.find((r) => r.kind === "assignment" && r.ref === a.slug);

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Work</div>
          <h1>Assignments</h1>
          <p>Each assignment comes with its own GitHub repository. What is pushed before the deadline is your submission.</p>
        </div>
      </div>
      {error && <Alert tone="ko">{error}</Alert>}
      {assignments && !githubLogin && (
        <div style={{ marginBottom: 20 }}><Alert tone="gold" icon="github">No GitHub username is linked to your account, so no repository can be created for you. Send it to the ENKI team.</Alert></div>
      )}
      <div style={{ marginBottom: 18 }}>
        <div className="seg" role="group" aria-label="Show">
          <button aria-pressed={tab === "open"} onClick={() => setTab("open")}>In progress · {open.length}</button>
          <button aria-pressed={tab === "closed"} onClick={() => setTab("closed")}>Closed · {closed.length}</button>
        </div>
      </div>
      {!assignments ? <div className="empty"><Spinner /></div> : !shown.length ? (
        <div className="card">
          {tab === "open"
            ? <Empty title="Nothing in progress">When an assignment is given to your promotion, it appears here with its deadline and your repository.</Empty>
            : <Empty title="Nothing closed yet">Assignments move here once their deadline has passed.</Empty>}
        </div>
      ) : (
        <div className="a-grid">{shown.map((a) => <AssignmentCard key={a.id} a={a} result={score(a)} />)}</div>
      )}
    </div>
  );
}
