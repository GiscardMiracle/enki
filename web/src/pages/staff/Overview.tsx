import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon, type IconName } from "../../components/Icon";
import { Alert, Avatar } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { ago, fullDate } from "../../lib/format";

interface Overview {
  students: number; staff: number; student_groups: number; staff_groups: number; published: number; pending: number; invited: number;
  deadlines: { id: number; title: string; due_at: number; locked_at: number | null; joined: number; repos: number; students: number }[];
  tests: { id: number; status: string; score: string | null; finished_at: number; assignment_id: number; title: string; first_name: string; last_name: string; github_login: string | null }[];
  defenses: { assignment_id: number; title: string; next_at: number; slots: number; to_grade: number; published_at: number | null }[];
  exams: { id: number; title: string; opens_at: number; closes_at: number; minutes: number; started: number; flagged: number }[];
  attention: { repo_errors: number; no_github: number; github_queue: number; pending: number; invited: number; drafts: number };
  activity: { at: number; verb: string; target: string; first_name: string | null; last_name: string | null }[];
}

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function Panel({ icon, title, to, urgent, children }: { icon: IconName; title: string; to?: string; urgent?: boolean; children: ReactNode }) {
  return (
    <section className={`card panel ${urgent ? "dash-urgent" : ""}`}>
      <header className="panel-head">
        <span className="panel-icon"><Icon name={icon} size={15} /></span>
        <h3>{title}</h3>
        <div className="grow" />
        {to && <Link to={to} className="small">See all <Icon name="chevronRight" size={12} /></Link>}
      </header>
      <div className="panel-body">{children}</div>
    </section>
  );
}

const Quiet = ({ children }: { children: ReactNode }) => <p className="mute small panel-quiet">{children}</p>;

function scoreTone(status: string, score: string | null) {
  const m = score?.match(/^\s*([\d.]+)\s*\/\s*([\d.]+)/);
  const r = m && Number(m[2]) ? Number(m[1]) / Number(m[2]) : status === "success" ? 1 : 0;
  return r >= 1 ? "badge-ok" : r >= 0.5 ? "badge-warn" : "badge-ko";
}

export default function Overview() {
  const { me, can } = useAuth();
  const [o, setO] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.get<Overview>("/api/overview").then(setO, (e) => setError(errorText(e))); }, []);

  const tiles: [IconName, string, number | undefined, string, string?][] = [
    ["users", "Students", o?.students, `${o?.student_groups ?? "–"} promotion${o?.student_groups === 1 ? "" : "s"}`, "/groups"],
    ["shield", "Staff", o?.staff, `${o?.staff_groups ?? "–"} staff group${o?.staff_groups === 1 ? "" : "s"}`, "/groups"],
    ["scroll", "Published assignments", o?.published, o?.attention.drafts ? `${o.attention.drafts} draft${o.attention.drafts === 1 ? "" : "s"} waiting` : "no draft waiting", "/assignments"],
    ["mail", "Invitations pending", o?.invited, "have not chosen a password yet", can("users.manage") ? "/users" : undefined],
  ];

  const a = o?.attention;
  const alerts: [IconName, string, string?][] = !a ? [] : ([
    a.repo_errors ? ["alert", `${a.repo_errors} repositor${a.repo_errors === 1 ? "y" : "ies"} failed on GitHub`, "/assignments"] : null,
    a.no_github ? ["github", `${a.no_github} student${a.no_github === 1 ? "" : "s"} without a GitHub username`, can("users.manage") ? "/users" : undefined] : null,
    a.pending ? ["hourglass", `${a.pending} account${a.pending === 1 ? "" : "s"} waiting for a group`, "/groups"] : null,
    a.github_queue ? ["refresh", `${a.github_queue} GitHub operation${a.github_queue === 1 ? "" : "s"} in progress`] : null,
  ].filter(Boolean) as [IconName, string, string?][]);

  return (
    <div className="page page-wide">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">{new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</div>
          <h1>{greeting()}, <span className="gold-text">{me?.user.first_name}</span></h1>
          <p>The state of the archive at a glance.</p>
        </div>
      </div>
      {error && <Alert tone="ko">{error}</Alert>}

      <div className="stats">
        {tiles.map(([icon, label, value, hint, to]) => {
          const body = (
            <>
              <div className="ring" />
              <div className="label"><Icon name={icon} /> {label}</div>
              <div className="value">{value ?? <span className="skeleton" style={{ display: "inline-block", width: 48, height: 34 }} />}</div>
              <div className="hint">{hint}</div>
            </>
          );
          return to ? <Link key={label} to={to} className="card stat stat-link">{body}</Link> : <div key={label} className="card stat">{body}</div>;
        })}
      </div>

      {o && (
        <div className="dash">
          <div className="dash-col">
            <Panel icon="hourglass" title="Upcoming deadlines" to="/assignments">
              {!o.deadlines.length ? <Quiet>No published assignment is running.</Quiet> : o.deadlines.map((d) => (
                <Link key={d.id} to={`/assignments/${d.id}`} className="dash-row">
                  <div className="grow" style={{ minWidth: 0 }}>
                    <b>{d.title}</b>
                    <div className="progress" style={{ marginTop: 8 }} title={`${d.joined} of ${d.students} students joined their repository`}>
                      <span style={{ width: `${d.students ? (d.joined / d.students) * 100 : 0}%`, background: "var(--ok)" }} />
                    </div>
                    <span className="mute small">{d.joined}/{d.students} joined · {fullDate(d.due_at)}</span>
                  </div>
                  <Countdown due={d.due_at} locked={!!d.locked_at} />
                </Link>
              ))}
            </Panel>
            <Panel icon="sparkle" title="Latest test runs">
              {!o.tests.length ? <Quiet>Results published from Agora appear here.</Quiet> : o.tests.map((t) => (
                <Link key={t.id} to={`/assignments/${t.assignment_id}`} className="dash-row">
                  <Avatar first={t.first_name} last={t.last_name} github={t.github_login} size={28} />
                  <div className="grow" style={{ minWidth: 0 }}>
                    <b>{t.first_name} {t.last_name}</b>
                    <div className="mute small">{t.title} · {ago(t.finished_at)}</div>
                  </div>
                  <span className={`badge ${scoreTone(t.status, t.score)}`}>{t.score ?? t.status}</span>
                </Link>
              ))}
            </Panel>
            <div className="dash-pair">
              <Panel icon="star" title="Defenses">
                {!o.defenses.length ? <Quiet>No defense to run or grade.</Quiet> : o.defenses.map((d) => (
                  <Link key={d.assignment_id} to={`/assignments/${d.assignment_id}`} className="dash-row">
                    <div className="grow" style={{ minWidth: 0 }}>
                      <b>{d.title}</b>
                      <div className="mute small">{d.next_at * 1000 > Date.now() ? `starts ${fullDate(d.next_at)}` : `started ${ago(d.next_at)}`} · {d.slots} slots</div>
                    </div>
                    {d.to_grade ? <span className="badge badge-warn">{d.to_grade} to grade</span>
                      : d.published_at ? <span className="badge badge-gold">published</span> : <span className="badge badge-ok">graded</span>}
                  </Link>
                ))}
              </Panel>
              <Panel icon="hourglass" title="Live exams" to="/exams">
                {!o.exams.length ? <Quiet>No exam scheduled.</Quiet> : o.exams.map((e) => {
                  const live = e.opens_at * 1000 <= Date.now() && e.closes_at * 1000 > Date.now();
                  return (
                    <Link key={e.id} to={`/exams/${e.id}`} className="dash-row">
                      <div className="grow" style={{ minWidth: 0 }}>
                        <b>{e.title}</b>
                        <div className="mute small">{live ? `${e.started} started` : `opens ${fullDate(e.opens_at)}`} · {e.minutes} min</div>
                      </div>
                      {live ? <span className="badge badge-ko badge-dot">live</span> : <span className="badge badge-lapis">upcoming</span>}
                      {e.flagged > 0 && <span className="badge badge-ko">{e.flagged} flagged</span>}
                    </Link>
                  );
                })}
              </Panel>
            </div>
          </div>
          <div className="dash-col">
            <Panel icon="alert" title="Needs attention" urgent={alerts.length > 0}>
              {!alerts.length ? <Quiet><Icon name="check" size={14} /> Everything is in order.</Quiet> : alerts.map(([icon, text, to]) => {
                const row = <><span className="panel-icon small-icon"><Icon name={icon} size={14} /></span><span className="grow">{text}</span>{to && <Icon name="chevronRight" size={14} />}</>;
                return to ? <Link key={text} to={to} className="dash-row">{row}</Link> : <div key={text} className="dash-row">{row}</div>;
              })}
            </Panel>
            {o.activity.length > 0 && (
              <Panel icon="scroll" title="Recent activity">
                <ol className="timeline">
                  {o.activity.map((x, i) => (
                    <li key={i}>
                      <span className="small"><b>{x.first_name ? `${x.first_name} ${x.last_name}` : "ENKI"}</b> {x.verb} <span className="mono">{x.target}</span></span>
                      <span className="mute small">{ago(x.at)}</span>
                    </li>
                  ))}
                </ol>
              </Panel>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
