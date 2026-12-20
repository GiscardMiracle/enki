import { useNavigate } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { Stat } from "../../components/Panel";
import { Empty, Spinner } from "../../components/ui";
import { ago, fullDate } from "../../lib/format";
import { scoreRatio, scoreTone, useStudent } from "../../lib/student";
import type { MyResult } from "../../lib/types";

interface Line { key: string; title: string; kind: "Assignment" | "Exam"; to: string; r?: MyResult }

function ScoreBar({ r }: { r: MyResult }) {
  const v = scoreRatio(r.status, r.score);
  const tone = scoreTone(v);
  return (
    <div className="row" style={{ gap: 10 }}>
      <div className="progress" style={{ width: 90, flex: "none" }}><span style={{ width: `${Math.round(v * 100)}%`, background: `var(--${tone})` }} /></div>
      <span className={`badge badge-${tone}`}>{r.score ?? r.status}</span>
    </div>
  );
}

export default function ResultsPage() {
  const { assignments, exams, results, defenses } = useStudent();
  const go = useNavigate();
  const loading = !assignments || !exams || !results || !defenses;

  // Every assignment, run or not; exams only once they have a run.
  const lines: Line[] = [
    ...(assignments ?? []).map((a) => ({ key: `a${a.id}`, title: a.title, kind: "Assignment" as const, to: `/assignments/${a.slug}`,
      r: results?.find((r) => r.kind === "assignment" && r.ref === a.slug) })),
    ...(results ?? []).filter((r) => r.kind === "exam").map((r) => ({ key: `e${r.ref}`, title: r.title, kind: "Exam" as const, to: `/exams/${r.ref}`, r })),
  ].sort((x, y) => (y.r?.finished_at ?? 0) - (x.r?.finished_at ?? 0));
  const ran = lines.filter((l) => l.r);
  const avg = ran.length ? Math.round((ran.reduce((s, l) => s + scoreRatio(l.r!.status, l.r!.score), 0) / ran.length) * 100) : null;
  const style = ran.reduce((s, l) => ({ major: s.major + (l.r!.style?.major ?? 0), minor: s.minor + (l.r!.style?.minor ?? 0) }), { major: 0, minor: 0 });
  const graded = (defenses ?? []).filter((d) => d.result);

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Progress</div>
          <h1>Results</h1>
          <p>The latest test run of each piece of work, and your defense grades. Open a line to see which tests failed.</p>
        </div>
      </div>
      {loading ? <div className="empty"><Spinner /></div> : (
        <div className="stack" style={{ gap: 28 }}>
          <div className="stats stats-3" style={{ marginBottom: 0 }}>
            <Stat icon="chart" label="Average test score" value={avg === null ? "–" : `${avg}%`} hint={`over ${ran.length} of ${lines.length} piece${lines.length === 1 ? "" : "s"} of work`} />
            <Stat icon="alert" label="Coding style faults" value={ran.length ? style.major : "–"} hint={ran.length ? `major · ${style.minor} minor, in your latest runs` : "no run yet"} />
            <Stat icon="podium" label="Defenses graded" value={graded.length} hint={`of ${defenses!.length} scheduled`} />
          </div>

          <section className="card">
            <div className="card-head"><h3>Tests</h3></div>
            {!lines.length ? <Empty title="No result yet">Test runs shared by the ENKI team appear here.</Empty> : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Work</th><th>Latest score</th><th>Coding style</th><th>Runs</th><th>Last run</th><th className="shrink" /></tr></thead>
                  <tbody>
                    {lines.map((l) => (
                      <tr key={l.key} onClick={() => go(l.to)} style={{ cursor: "pointer" }}>
                        <td><b style={{ fontWeight: 600 }}>{l.title}</b><div className="mute small">{l.kind}</div></td>
                        <td>{l.r ? <ScoreBar r={l.r} /> : <span className="mute small">no run yet</span>}</td>
                        <td>{l.r?.style ? <span className="badge mono" title="major · minor · info">{l.r.style.major} · {l.r.style.minor} · {l.r.style.info}</span> : <span className="mute">–</span>}</td>
                        <td className="mono">{l.r?.runs ?? 0}</td>
                        <td className="small" title={l.r ? fullDate(l.r.finished_at) : undefined}>{l.r ? ago(l.r.finished_at) : <span className="mute">–</span>}</td>
                        <td className="shrink"><Icon name="chevronRight" size={16} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card">
            <div className="card-head"><h3>Defenses</h3></div>
            {!defenses!.length ? <Empty title="No defense yet">Grades appear here once the ENKI team publishes them.</Empty> : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Assignment</th><th>Date</th><th>Grade</th></tr></thead>
                  <tbody>
                    {defenses!.map((d) => {
                      const r = d.result;
                      return (
                        <tr key={d.slug} onClick={() => go("/defenses")} style={{ cursor: "pointer" }}>
                          <td><b style={{ fontWeight: 600 }}>{d.title}</b></td>
                          <td className="small">{fullDate(d.starts_at)}</td>
                          <td>{!r ? <span className="mute small">{d.starts_at * 1000 > Date.now() ? "upcoming" : "not published yet"}</span>
                            : r.status === "absent" ? <span className="badge badge-ko">absent</span>
                            : <span className={`badge badge-${scoreTone(r.max ? r.total / r.max : 0)}`}>{r.total} / {r.max}</span>}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
