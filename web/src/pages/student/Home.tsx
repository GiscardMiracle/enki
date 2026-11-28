import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon } from "../../components/Icon";
import { Alert, Empty, Spinner } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fullDate } from "../../lib/format";
import type { StudentAssignment } from "../../lib/types";
import { DefenseCard, useMyDefenses } from "./Results";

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

export default function StudentHome() {
  const { me } = useAuth();
  const [data, setData] = useState<{ assignments: StudentAssignment[]; github_login: string | null } | null>(null);
  const [error, setError] = useState("");
  const defenses = useMyDefenses();
  const [exams, setExams] = useState<{ id: number; title: string; opens_at: number; closes_at: number; minutes: number; session: { submitted_at: number | null } | null }[]>([]);
  useEffect(() => { api.get<typeof exams>("/api/me/exams").then(setExams, () => undefined); }, []);
  useEffect(() => { api.get<typeof data>("/api/me/assignments").then(setData, (e) => setError(errorText(e))); }, []);

  const now = Date.now() / 1000;
  const open = data?.assignments.filter((a) => a.due_at > now && !a.locked_at) ?? [];
  const past = data?.assignments.filter((a) => a.due_at <= now || a.locked_at) ?? [];
  const invites = open.filter((a) => a.repo?.state === "invited");

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Your workspace</div>
          <h1>Welcome, <span className="gold-text">{me?.user.first_name}</span></h1>
          <p>Your assignments, defenses and results gather here.</p>
        </div>
      </div>
      {error && <Alert tone="ko">{error}</Alert>}
      {data && !data.github_login && (
        <div style={{ marginBottom: 20 }}><Alert tone="gold" icon="github">No GitHub username is linked to your account, so no repository can be created for you. Send it to the ENKI team.</Alert></div>
      )}
      {invites.length > 0 && (
        <div style={{ marginBottom: 20 }}>
          <Alert tone="gold" icon="mail">
            {invites.length === 1 ? "A repository invitation is" : `${invites.length} repository invitations are`} waiting on GitHub.
            Accept {invites.length === 1 ? "it" : "them"} to start pushing.
          </Alert>
        </div>
      )}
      {/* Exams and defenses do not depend on assignments: show them even when there is none. */}
      {!data ? <div className="empty"><Spinner /></div> : !data.assignments.length && !exams.length && !defenses.length ? (
        <div className="card"><Empty title="No assignment yet">When an assignment is given to your promotion, it appears here with its deadline and your repository.</Empty></div>
      ) : (
        <div className="stack" style={{ gap: 32 }}>
          {exams.length > 0 && (
            <section>
              <h2 style={{ fontSize: 18, marginBottom: 14 }}>Live exams</h2>
              <div className="a-grid">{exams.map((e) => (
                <Link key={e.id} to={`/exams/${e.id}`} className="card a-card framed">
                  <div className="row"><span className="badge badge-lapis">{e.minutes} min</span><div className="grow" />
                    {e.session?.submitted_at ? <span className="badge badge-ok">submitted</span> : e.session ? <span className="badge badge-warn badge-dot">in progress</span> : null}</div>
                  <h3>{e.title}</h3>
                  <span className="mute small">{fullDate(e.opens_at)} → {fullDate(e.closes_at)}</span>
                </Link>
              ))}</div>
            </section>
          )}
          {defenses.length > 0 && (
            <section>
              <h2 style={{ fontSize: 18, marginBottom: 14 }}>Defenses</h2>
              <div className="a-grid">{defenses.map((d) => <DefenseCard key={d.slug} d={d} />)}</div>
            </section>
          )}
          {open.length > 0 && <Cards title="In progress" items={open} />}
          {past.length > 0 && <Cards title="Closed" items={past} />}
        </div>
      )}
    </div>
  );
}

function Cards({ title, items }: { title: string; items: StudentAssignment[] }) {
  return (
    <section>
      <h2 style={{ fontSize: 18, marginBottom: 14 }}>{title}</h2>
      <div className="a-grid">
        {items.map((a) => (
          <Link key={a.id} to={`/assignments/${a.slug}`} className="card a-card framed">
            <div className="row"><RepoBadge a={a} /><div className="grow" /><Countdown due={a.due_at} locked={!!a.locked_at} /></div>
            <div>
              <h3>{a.title}</h3>
              {a.summary && <p className="mute small" style={{ marginTop: 6 }}>{a.summary}</p>}
            </div>
            <div className="row small mute"><Icon name="hourglass" size={14} /> {fullDate(a.due_at)}</div>
          </Link>
        ))}
      </div>
    </section>
  );
}
