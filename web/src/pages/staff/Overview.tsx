import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Icon, type IconName } from "../../components/Icon";
import { Alert } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";

interface Stats { students: number; staff: number; pending: number; invited: number; student_groups: number; staff_groups: number }

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export default function Overview() {
  const { me, can } = useAuth();
  const [s, setS] = useState<Stats | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.get<Stats>("/api/overview").then(setS, (e) => setError(errorText(e))); }, []);

  const tiles: [IconName, string, number | undefined, string][] = [
    ["users", "Students", s?.students, `${s?.student_groups ?? "–"} promotion${s?.student_groups === 1 ? "" : "s"}`],
    ["shield", "Staff", s?.staff, `${s?.staff_groups ?? "–"} staff group${s?.staff_groups === 1 ? "" : "s"}`],
    ["hourglass", "Without a group", s?.pending, "See nothing until added to a group"],
    ["mail", "Invitations pending", s?.invited, "Have not chosen a password yet"],
  ];

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">{new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</div>
          <h1>{greeting()}, <span className="gold-text">{me?.user.first_name}</span></h1>
          <p>The state of the archive at a glance.</p>
        </div>
      </div>
      {error && <Alert tone="ko">{error}</Alert>}
      <div className="stats">
        {tiles.map(([icon, label, value, hint]) => (
          <div key={label} className="card stat">
            <div className="ring" />
            <div className="label"><Icon name={icon} /> {label}</div>
            <div className="value">{value ?? <span className="skeleton" style={{ display: "inline-block", width: 48, height: 34 }} />}</div>
            <div className="hint">{hint}</div>
          </div>
        ))}
      </div>

      {s && s.pending > 0 && can("groups.manage") && (
        <div style={{ marginBottom: 28 }}>
          <Alert tone="gold" icon="hourglass">
            {s.pending} account{s.pending === 1 ? " is" : "s are"} waiting for a group. <Link to="/groups">Assign them</Link> so they can get in.
          </Alert>
        </div>
      )}

      <div className="card card-pad framed" style={{ display: "grid", gap: 18 }}>
        <div>
          <div className="eyebrow">Roadmap</div>
          <h3 style={{ fontSize: 18, marginTop: 8 }}>What comes next on ENKI</h3>
        </div>
        <div style={{ display: "grid", gap: 12, gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
          {([
            ["github", "GitHub organization", "One secret team and one repository per student for every assignment."],
            ["scroll", "Assignments", "Deadlines, automatic push lock, student view."],
            ["star", "Defenses", "Slots, grading rubric, feedback published on demand."],
            ["sparkle", "Agora results", "Test runs published to each student."],
            ["hourglass", "Live exams", "Timed, full-screen, every focus loss flagged."],
          ] as [IconName, string, string][]).map(([icon, t, d]) => (
            <div key={t} className="row" style={{ alignItems: "flex-start", gap: 12 }}>
              <span className="avatar" style={{ ["--s" as string]: "36px" }}><Icon name={icon} size={17} /></span>
              <div><b style={{ fontWeight: 600 }}>{t}</b><p className="mute small">{d}</p></div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
