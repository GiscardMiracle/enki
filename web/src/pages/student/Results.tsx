import { useEffect, useState } from "react";
import { Icon } from "../../components/Icon";
import { Modal, Spinner } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { ago, fullDate } from "../../lib/format";
import type { MyDefense, TestResult } from "../../lib/types";

/** Score like "83/119" -> 0.69; anything else -> null. */
function ratio(score: string | null): number | null {
  const m = score?.match(/^\s*([\d.]+)\s*\/\s*([\d.]+)/);
  return m && Number(m[2]) > 0 ? Number(m[1]) / Number(m[2]) : null;
}

function ScoreRing({ value, label }: { value: number | null; label: string }) {
  const r = 26, c = 2 * Math.PI * r, v = value ?? 0;
  const color = value === null ? "var(--mute)" : v >= 1 ? "var(--ok)" : v >= 0.5 ? "var(--warn)" : "var(--ko)";
  return (
    <div style={{ position: "relative", width: 64, height: 64, flex: "none" }}>
      <svg viewBox="0 0 64 64" width="64" height="64" aria-hidden="true">
        <circle cx="32" cy="32" r={r} fill="none" stroke="var(--surface-3)" strokeWidth="5" />
        <circle cx="32" cy="32" r={r} fill="none" stroke={color} strokeWidth="5" strokeLinecap="round"
          strokeDasharray={`${c * v} ${c}`} transform="rotate(-90 32 32)" />
      </svg>
      <span style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", fontSize: 11.5, fontWeight: 650 }}>{label}</span>
    </div>
  );
}

/** Test runs shared with the student, from /api/me/assignments/<slug>/results or /api/me/exams/<id>/results. */
export function TestResults({ url, empty = "No test run has been shared with you yet." }: { url: string; empty?: string }) {
  const [rows, setRows] = useState<TestResult[] | null>(null);
  const [log, setLog] = useState<string | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  useEffect(() => { api.get<TestResult[]>(url).then(setRows, () => setRows([])); }, [url]);
  if (!rows) return <Spinner />;
  if (!rows.length) return <p className="mute small">{empty}</p>;
  const [last, ...older] = rows;
  const showLog = (id: number) => api.get<{ log: string }>(`/api/me/results/${id}/log`).then((r) => setLog(r.log), (e) => setLog(errorText(e)));

  const Run = ({ t, big }: { t: TestResult; big?: boolean }) => {
    const sections = t.failed.reduce<Record<string, string[]>>((m, [s, l]) => ({ ...m, [s || "Tests"]: [...(m[s || "Tests"] ?? []), l] }), {});
    const open = big || openId === t.id;
    return (
      <div className="stack-s" style={{ padding: big ? 0 : "10px 0", borderTop: big ? 0 : "1px solid var(--line)" }}>
        <button className="row" style={{ background: "none", border: 0, padding: 0, textAlign: "left", cursor: big ? "default" : "pointer" }}
          onClick={() => !big && setOpenId(open ? null : t.id)}>
          <ScoreRing value={t.status === "success" && ratio(t.score) === null ? 1 : ratio(t.score)} label={t.score ?? (t.status === "success" ? "OK" : "KO")} />
          <div className="grow">
            <b style={{ fontWeight: 600 }}>{t.job || "Tests"}</b>
            <div className="mute small">{fullDate(t.finished_at)} · {ago(t.finished_at)}{t.commit_sha ? ` · ${t.commit_sha.slice(0, 7)}` : ""}</div>
          </div>
          {t.style && <span className="badge mono" title="Coding style: major · minor · info">{t.style.major} {t.style.minor} {t.style.info}</span>}
          {!big && <Icon name="chevronRight" size={16} />}
        </button>
        {open && (
          <div className="stack-s" style={{ paddingLeft: 76 }}>
            {t.status === "timeout" && <span className="badge badge-ko">timed out</span>}
            {t.status === "error" && <span className="badge badge-ko">could not run (build or clone error)</span>}
            {Object.entries(sections).map(([s, labels]) => (
              <div key={s}><span className="label">{s}</span>
                <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{labels.map((l, i) => <li key={i} className="small mono" style={{ color: "var(--ko)" }}>{l}</li>)}</ul></div>
            ))}
            {!t.failed.length && t.status === "success" && <span className="small" style={{ color: "var(--ok)" }}>Every test passed.</span>}
            {t.has_log && <button className="btn btn-sm" style={{ justifySelf: "start" }} onClick={() => showLog(t.id)}><Icon name="file" /> Full output</button>}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="stack">
      <Run t={last} big />
      {older.length > 0 && <div><span className="label">Earlier runs</span>{older.map((t) => <Run key={t.id} t={t} />)}</div>}
      {log !== null && (
        <Modal onClose={() => setLog(null)}>
          <div className="stack" style={{ maxWidth: "100%" }}>
            <h3 style={{ fontSize: 16 }}>Test output</h3>
            <pre style={{ maxHeight: "60vh", overflow: "auto", background: "#07080d", color: "#d8d2c2", padding: 14, borderRadius: 10, fontSize: 12, margin: 0 }}>{log}</pre>
          </div>
        </Modal>
      )}
    </div>
  );
}

export function DefenseCard({ d }: { d: MyDefense }) {
  const r = d.result;
  return (
    <div className="card card-pad framed stack">
      <div className="row"><span className="label grow">Defense · {d.title}</span>
        {r ? <span className="badge badge-gold badge-dot">results out</span> : <span className="badge badge-lapis badge-dot">{d.starts_at * 1000 > Date.now() ? "upcoming" : "done"}</span>}</div>
      <div className="row"><Icon name="hourglass" size={16} /><span>{fullDate(d.starts_at)} · {d.minutes} min</span></div>
      {d.location && <div className="row"><Icon name="home" size={16} /><span>{d.location}</span></div>}
      {r && (r.status === "absent" ? <span className="badge badge-ko">marked absent</span> : (
        <div className="stack-s">
          <div className="row"><ScoreRing value={r.max ? r.total / r.max : null} label={`${r.total}/${r.max}`} /><b style={{ fontSize: 15 }}>Your grade</b></div>
          {r.criteria.map((c) => (
            <div key={c.label} className="row small"><span className="grow">{c.label}</span><span className="mono">{c.points ?? "–"} / {c.max}</span></div>
          ))}
          {r.feedback && <blockquote style={{ margin: "6px 0 0", padding: "6px 12px", borderLeft: "3px solid var(--gold)", whiteSpace: "pre-wrap" }} className="small">{r.feedback}</blockquote>}
        </div>
      ))}
    </div>
  );
}

export function useMyDefenses() {
  const [d, setD] = useState<MyDefense[]>([]);
  useEffect(() => { api.get<MyDefense[]>("/api/me/defenses").then(setD, () => undefined); }, []);
  return d;
}
