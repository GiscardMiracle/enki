import { Link } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon, type IconName } from "../../components/Icon";
import { Panel, Quiet, Stat } from "../../components/Panel";
import { Alert, Spinner } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { ago, dayLabel, dayPhrase, greeting, span, timeOf } from "../../lib/format";
import { examState, isOpen, nowSec, planEvents, useStudent } from "../../lib/student";
import { RepoBadge, ScoreBadge } from "./Assignments";
import { EventRow } from "./Planning";

/** The student's landing page: what is live, what comes next, what to do. Details live on their own pages. */
export default function StudentHome() {
  const { me } = useAuth();
  const data = useStudent();
  const { assignments, exams, defenses, results, githubLogin, error } = data;
  const now = nowSec();

  if (!assignments || !exams || !defenses || !results) {
    return <div className="page"><div className="empty"><Spinner /></div></div>;
  }

  const open = assignments.filter((a) => isOpen(a, now));
  const live = exams.filter((e) => ["running", "open"].includes(examState(e, now)));
  const next = planEvents(data).filter((e) => (e.end ?? e.at) > now).slice(0, 5);
  const nextDeadline = open[0];
  const nextDefense = defenses.find((d) => d.starts_at + d.minutes * 60 > now);
  const last = results[0];

  const todo: [IconName, string, string][] = [
    ...(!githubLogin ? [["github", "Send your GitHub username to the ENKI team: no repository can be created without it", "/guide#github"] as [IconName, string, string]] : []),
    ...open.filter((a) => a.repo?.state === "invited").map((a) => ["mail", `Accept the repository invitation for ${a.title}`, `/assignments/${a.slug}`] as [IconName, string, string]),
    ...open.filter((a) => a.due_at - now < 2 * 86400).map((a) => ["hourglass", `${a.title} is due in ${span(a.due_at - now)}: push your work`, `/assignments/${a.slug}`] as [IconName, string, string]),
    ...defenses.filter((d) => d.starts_at > now && d.starts_at - now < 2 * 86400).map((d) => ["podium", `Defense for ${d.title} ${dayPhrase(d.starts_at)} at ${timeOf(d.starts_at)}`, "/defenses"] as [IconName, string, string]),
  ];

  return (
    <div className="page page-wide">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">{new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</div>
          <h1>{greeting()}, <span className="gold-text">{me?.user.first_name}</span></h1>
          <p>What is coming up, and what needs you today.</p>
        </div>
      </div>
      {error && <Alert tone="ko">{error}</Alert>}

      {live.map((e) => {
        const running = examState(e, now) === "running";
        return (
          <div key={e.id} className="card live-banner">
            <span className="panel-icon"><Icon name="hourglass" size={20} /></span>
            <div className="grow">
              <b>{running ? "Your exam is running" : "An exam is open"} · {e.title}</b>
              <div className="mute small">{running ? `${span(e.session!.ends_at - now)} left` : `${e.minutes} min once started · closes ${dayPhrase(e.closes_at)} at ${timeOf(e.closes_at)}`}</div>
            </div>
            <Link to={`/exams/${e.id}`} className="btn btn-gold"><Icon name={running ? "play" : "arrowRight"} /> {running ? "Resume" : "Enter the room"}</Link>
          </div>
        );
      })}

      <div className="stats">
        <Stat icon="scroll" label="In progress" value={open.length} to="/assignments"
          hint={open.length ? `assignment${open.length === 1 ? "" : "s"} to push` : "nothing to hand in"} />
        <Stat icon="hourglass" label="Next deadline" value={nextDeadline ? span(nextDeadline.due_at - now) : "–"} to={nextDeadline ? `/assignments/${nextDeadline.slug}` : "/planning"}
          hint={nextDeadline ? nextDeadline.title : "no deadline ahead"} />
        <Stat icon="chart" label="Latest score" value={last ? last.score ?? last.status : "–"} to="/results"
          hint={last ? `${last.title} · ${ago(last.finished_at)}` : "no test run yet"} />
        <Stat icon="podium" label="Next defense" value={nextDefense ? timeOf(nextDefense.starts_at) : "–"} to="/defenses"
          hint={nextDefense ? `${dayLabel(nextDefense.starts_at)} · ${nextDefense.title}` : "none scheduled"} />
      </div>

      <div className="dash">
        <div className="dash-col">
          <Panel icon="calendar" title="Coming up" to="/planning">
            {!next.length ? <Quiet>Nothing planned yet.</Quiet> : next.map((e) => <EventRow key={e.key} e={e} showDay />)}
          </Panel>
          <Panel icon="scroll" title="Assignments in progress" to="/assignments">
            {!open.length ? <Quiet>No assignment to hand in right now.</Quiet> : open.map((a) => {
              const r = results.find((x) => x.kind === "assignment" && x.ref === a.slug);
              return (
                <Link key={a.id} to={`/assignments/${a.slug}`} className="dash-row">
                  <div className="grow" style={{ minWidth: 0 }}>
                    <b>{a.title}</b>
                    <div className="row" style={{ gap: 6, marginTop: 6 }}><RepoBadge a={a} />{r && <ScoreBadge r={r} />}</div>
                  </div>
                  <Countdown due={a.due_at} locked={!!a.locked_at} />
                </Link>
              );
            })}
          </Panel>
        </div>
        <div className="dash-col">
          <Panel icon="alert" title="To do" urgent={todo.length > 0}>
            {!todo.length ? <Quiet><Icon name="check" size={14} /> Nothing urgent.</Quiet> : todo.map(([icon, text, to]) => (
              <Link key={text} to={to} className="dash-row">
                <span className="panel-icon small-icon"><Icon name={icon} size={14} /></span>
                <span className="grow small">{text}</span>
                <Icon name="chevronRight" size={14} />
              </Link>
            ))}
          </Panel>
          <Panel icon="chart" title="Latest results" to="/results">
            {!results.length ? <Quiet>Test runs appear here once the ENKI team shares them.</Quiet> : results.slice(0, 4).map((r) => (
              <Link key={`${r.kind}${r.ref}`} to={r.kind === "exam" ? `/exams/${r.ref}` : `/assignments/${r.ref}`} className="dash-row">
                <div className="grow" style={{ minWidth: 0 }}>
                  <b>{r.title}</b>
                  <div className="mute small">{r.kind === "exam" ? "Exam" : "Assignment"} · {ago(r.finished_at)}</div>
                </div>
                <ScoreBadge r={r} />
              </Link>
            ))}
          </Panel>
          <Panel icon="book" title="New here?">
            <Link to="/guide" className="dash-row">
              <span className="grow small">How repositories, tests, exams and defenses work on ENKI.</span>
              <Icon name="chevronRight" size={14} />
            </Link>
          </Panel>
        </div>
      </div>
    </div>
  );
}
