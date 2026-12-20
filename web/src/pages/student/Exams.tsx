import { Link } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { Alert, Empty, Spinner } from "../../components/ui";
import { fullDate, span } from "../../lib/format";
import { examState, nowSec, useStudent, type ExamState } from "../../lib/student";
import type { MyExam, MyResult } from "../../lib/types";
import { ScoreBadge } from "./Assignments";

const STATE: Record<ExamState, [string, string]> = {
  running: ["badge-ko badge-dot", "in progress"],
  open: ["badge-ko badge-dot", "open now"],
  upcoming: ["badge-lapis", "upcoming"],
  submitted: ["badge-ok", "submitted"],
  missed: ["", "not taken"],
};

export function ExamCard({ e, result }: { e: MyExam; result?: MyResult }) {
  const now = nowSec();
  const st = examState(e, now);
  const [tone, label] = STATE[st];
  const left = e.session ? e.session.ends_at - now : 0;
  return (
    <Link to={`/exams/${e.id}`} className="card a-card framed">
      <div className="row"><span className={`badge ${tone}`}>{label}</span><div className="grow" /><span className="badge">{e.minutes} min</span></div>
      <h3>{e.title}</h3>
      <div className="mute small stack-s" style={{ gap: 4 }}>
        <span>Opens {fullDate(e.opens_at)}</span>
        <span>Closes {fullDate(e.closes_at)}</span>
      </div>
      <div className="row small">
        {st === "running" && <span className="btn btn-gold btn-sm"><Icon name="play" /> Resume · {span(left)} left</span>}
        {st === "open" && <span className="btn btn-gold btn-sm"><Icon name="hourglass" /> Enter the room</span>}
        {st === "upcoming" && <span className="mute">Opens in {span(e.opens_at - now)}</span>}
        {st === "submitted" && <span className="mute">Submitted{e.session?.submitted_at ? ` ${fullDate(e.session.submitted_at)}` : ""}</span>}
        {st === "missed" && <span className="mute">Closed without being started</span>}
        <div className="grow" />
        {result && <ScoreBadge r={result} />}
      </div>
    </Link>
  );
}

export default function MyExams() {
  const { exams, results } = useStudent();
  const now = nowSec();
  const result = (e: MyExam) => results?.find((r) => r.kind === "exam" && r.ref === String(e.id));
  const byState = (...s: ExamState[]) => (exams ?? []).filter((e) => s.includes(examState(e, now)));
  const sections: [string, MyExam[]][] = [
    ["Now", byState("running", "open")],
    ["Upcoming", byState("upcoming")],
    ["Past", byState("submitted", "missed").reverse()],
  ];

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Work</div>
          <h1>Live exams</h1>
          <p>An exam can be started any time its window is open. Once started, the clock runs for its full length: plan for it.</p>
        </div>
      </div>
      <div style={{ marginBottom: 24 }}>
        <Alert tone="info" icon="info">
          The room is full screen. Leaving it, switching tab or pasting text is shown to the proctors. Your work is saved every
          5 seconds and submitted by itself when time is up.
        </Alert>
      </div>
      {!exams ? <div className="empty"><Spinner /></div> : !exams.length ? (
        <div className="card"><Empty title="No exam yet">Exams given to your promotion appear here with their opening window.</Empty></div>
      ) : (
        <div className="stack" style={{ gap: 32 }}>
          {sections.filter(([, list]) => list.length).map(([title, list]) => (
            <section key={title}>
              <h2 style={{ fontSize: 18, marginBottom: 14 }}>{title}</h2>
              <div className="a-grid">{list.map((e) => <ExamCard key={e.id} e={e} result={result(e)} />)}</div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
