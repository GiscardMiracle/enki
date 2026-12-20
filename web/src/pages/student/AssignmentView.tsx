import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon } from "../../components/Icon";
import { Markdown } from "../../components/Markdown";
import { Alert, CopyLink, Empty, Spinner } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { fullDate } from "../../lib/format";
import type { StudentAssignment } from "../../lib/types";
import { useStudent } from "../../lib/student";
import { RepoBadge } from "./Assignments";
import { DefenseCard, TestResults } from "./Results";

export default function AssignmentView() {
  const { slug } = useParams();
  const [a, setA] = useState<StudentAssignment | null>(null);
  const [error, setError] = useState("");
  const { defenses } = useStudent();
  useEffect(() => { api.get<StudentAssignment>(`/api/me/assignments/${slug}`).then(setA, (e) => setError(errorText(e))); }, [slug]);

  if (error) return <div className="page"><Alert tone="ko">{error}</Alert></div>;
  if (!a) return <div className="page"><div className="empty"><Spinner /></div></div>;

  const r = a.repo;
  const closed = !!a.locked_at || a.due_at * 1000 <= Date.now();
  const accepted = r?.state === "active" || r?.state === "locked";
  const ssh = r?.url ? r.url.replace("https://github.com/", "git@github.com:") + ".git" : "";
  const steps = [
    { title: "Accept the invitation", done: accepted, now: r?.state === "invited",
      body: r?.state === "invited" && r.invitation_url ? <a className="btn btn-gold btn-sm" href={r.invitation_url} target="_blank" rel="noreferrer"><Icon name="github" /> Open the invitation</a>
        : accepted ? "Done." : "Your repository is being prepared." },
    { title: "Clone your repository", done: false, now: accepted && !closed, body: ssh ? <CopyLink value={`git clone ${ssh}`} /> : "Available once the invitation is accepted." },
    { title: "Push before the deadline", done: closed, now: accepted && !closed,
      body: closed ? "The deadline has passed: your repository is now read-only. What was pushed is your submission." : `Only what is pushed by ${fullDate(a.due_at)} counts.` },
  ];

  return (
    <div className="page">
      <Link to="/assignments" className="btn btn-ghost btn-sm" style={{ marginTop: 12 }}><Icon name="arrowLeft" /> Assignments</Link>
      <div className="page-head" style={{ marginTop: 10 }}>
        <div className="grow">
          <div className="row row-wrap" style={{ gap: 8, marginBottom: 10 }}><RepoBadge a={a} /><Countdown due={a.due_at} locked={!!a.locked_at} /></div>
          <h1>{a.title}</h1>
          {a.summary && <p>{a.summary}</p>}
        </div>
      </div>
      <div className="detail-grid" style={{ display: "grid", gap: 20, gridTemplateColumns: "minmax(0, 1fr) 340px", alignItems: "start" }}>
        <div className="stack" style={{ gap: 20 }}>
          <div className="card card-pad">{a.description ? <Markdown source={a.description} /> : <Empty title="No instructions" />}</div>
          <div className="card card-pad stack">
            <span className="label">Test results</span>
            <TestResults url={`/api/me/assignments/${a.slug}/results`} />
          </div>
        </div>
        <aside className="stack">
          <div className="card card-pad framed">
            <span className="label">Your repository</span>
            <p className="mono small" style={{ margin: "8px 0 18px", wordBreak: "break-all" }}>
              {r?.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.name}</a> : r?.name ?? "—"}
            </p>
            {r?.state === "no-github" ? <Alert tone="gold" icon="github">Send your GitHub username to the ENKI team to receive your repository.</Alert> : (
              <div className="steps">
                {steps.map((s, i) => (
                  <div key={s.title} className={`step ${s.done ? "done" : s.now ? "now" : ""}`}>
                    <span className="dot">{s.done ? <Icon name="check" size={14} /> : i + 1}</span>
                    <div><b>{s.title}</b><div className="mute small" style={{ marginTop: 6 }}>{s.body}</div></div>
                  </div>
                ))}
              </div>
            )}
          </div>
          {defenses?.filter((d) => d.slug === a.slug).map((d) => <DefenseCard key={d.slug} d={d} />)}
          <div className="card card-pad">
            <dl className="kv">
              {a.starts_at && <><dt>Opened</dt><dd>{fullDate(a.starts_at)}</dd></>}
              <dt>Deadline</dt><dd>{fullDate(a.due_at)}</dd>
              <dt>After it</dt><dd>{a.lock_at_due ? "repository becomes read-only" : "repository stays writable"}</dd>
            </dl>
          </div>
        </aside>
      </div>
    </div>
  );
}
