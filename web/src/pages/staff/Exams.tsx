import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { Alert, Avatar, Confirm, DateTimeInput, Drawer, Empty, Spinner, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { ago, fromLocalInput, fullDate, fullName, slugify, toLocalInput } from "../../lib/format";
import type { Group } from "../../lib/types";

interface ExamRow {
  id: number; slug: string; title: string; opens_at: number; closes_at: number; minutes: number; status: string; groups: number[];
  sessions: number; team_slug: string | null; repos: number;
}
interface ExamFull extends ExamRow { instructions: string; files: Record<string, string>; compiler: boolean }
interface SessionRow {
  id: number; user_id: number; username: string; first_name: string; last_name: string; github_login: string | null;
  started_at: number; ends_at: number; submitted_at: number | null; saved_at: number | null; flags: number; last_seen: number | null;
  repo_name: string | null; repo_state: "queued" | "pushed" | "error" | null; repo_url: string | null; repo_error: string | null;
  pushed_at: number | null; score: string | null; test_status: string | null;
  events: { at: number; kind: string; detail: string }[];
}

export default function Exams() {
  const { can } = useAuth();
  const [rows, setRows] = useState<ExamRow[] | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [editing, setEditing] = useState<ExamFull | "new" | null>(null);
  const [deleting, setDeleting] = useState<ExamRow | null>(null);
  const load = () => api.get<ExamRow[]>("/api/exams").then(setRows, () => setRows([]));
  useEffect(() => { load(); api.get<{ groups: Group[] }>("/api/groups").then((g) => setGroups(g.groups), () => undefined); }, []);
  const names = Object.fromEntries(groups.map((g) => [g.id, g.slug]));

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Teaching</div>
          <h1>Live exams</h1>
          <p>Timed and written in the browser, in full screen. Every focus loss, tab switch, full-screen exit and paste is recorded for the proctors.</p>
        </div>
        {can("exams.manage") && <button className="btn btn-gold" onClick={() => setEditing("new")}><Icon name="plus" /> New exam</button>}
      </div>
      {!rows ? <div className="empty"><Spinner /></div> : !rows.length ? <div className="card"><Empty title="No exam yet" /></div> : (
        <div className="a-grid">
          {rows.map((e) => (
            <div key={e.id} className="card a-card framed">
              <div className="row"><span className={e.status === "published" ? "badge badge-gold" : "badge"}>{e.status}</span><div className="grow" />
                <span className="badge badge-lapis">{e.minutes} min</span></div>
              <h3>{e.title}</h3>
              <span className="mute small">{fullDate(e.opens_at)} → {fullDate(e.closes_at)}</span>
              <div className="chips">{e.groups.map((g) => <span key={g} className="badge badge-lapis">{names[g] ?? g}</span>)}</div>
              <div className="row">
                {can("exams.proctor") && <Link className="btn btn-sm btn-gold" to={`/exams/${e.id}`}><Icon name="eye" /> Proctor · {e.sessions}</Link>}
                {can("exams.manage") && <button className="btn btn-sm" onClick={() => api.get<ExamFull>(`/api/exams/${e.id}`).then(setEditing)}><Icon name="edit" /> Edit</button>}
                {can("exams.manage") && <button className="btn btn-sm btn-ghost" title="Delete" aria-label="Delete" onClick={() => setDeleting(e)}><Icon name="trash" /></button>}
              </div>
            </div>
          ))}
        </div>
      )}
      {deleting && <DeleteExam e={deleting} onClose={() => setDeleting(null)} onDone={load} />}
      {editing && <ExamEditor initial={editing === "new" ? null : editing} groups={groups} onClose={() => setEditing(null)} onDone={load} />}
    </div>
  );
}

function DeleteExam({ e, onClose, onDone }: { e: ExamRow; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const onGithub = e.repos > 0 || !!e.team_slug;
  const guarded = onGithub || e.sessions > 0;
  const [keep, setKeep] = useState(false);
  const [typed, setTyped] = useState("");
  return (
    <Confirm title={`Delete ${e.title}?`} action="Delete for good" danger onClose={onClose} disabled={guarded && typed.trim() !== e.slug}
      body={!guarded ? "Nobody has started it: nothing is lost." : (
        <div className="stack-s">
          <p>
            The exam is removed from ENKI with the work of {e.sessions === 1 ? "the student" : `its ${e.sessions} students`}, their
            timelines and test results{onGithub && !keep ? <>, and on GitHub {e.repos > 0 && <><b>{e.repos === 1 ? "its repository" : `its ${e.repos} repositories`}</b> and </>}its
              team{e.team_slug && <> <span className="mono" style={{ whiteSpace: "nowrap" }}>{e.team_slug}</span></>}</> : null}.
            {" "}Download the ZIP first if you need the work. This cannot be undone.
          </p>
          {onGithub && <label className="check"><input type="checkbox" checked={keep} onChange={(ev) => setKeep(ev.target.checked)} />
            Keep the repositories and the team on GitHub</label>}
          <label className="field"><span>Type <span className="mono" style={{ textTransform: "none", letterSpacing: 0 }}>{e.slug}</span> to confirm</span>
            <input className="input input-mono" autoFocus value={typed} onChange={(ev) => setTyped(ev.target.value)} /></label>
        </div>
      )}
      onConfirm={() => api.del<{ github_deleted: number }>(`/api/exams/${e.id}${keep ? "?keep_github=true" : ""}`).then((r) => {
        toast(r.github_deleted ? `Deleted · ${r.github_deleted} GitHub repositor${r.github_deleted === 1 ? "y is" : "ies are"} being removed` : "Exam deleted", "ok");
        onDone();
      }, (err) => toast(errorText(err), "ko"))} />
  );
}

function RepoCell({ s, examId, onPushed }: { s: SessionRow; examId: string | undefined; onPushed: () => void }) {
  const toast = useToast();
  const retry = () => api.post(`/api/exams/${examId}/sessions/${s.id}/push`).then(() => { toast("Push queued", "ok"); onPushed(); }, (e) => toast(errorText(e), "ko"));
  switch (s.repo_state) {
    case "pushed":
      return <div className="row row-wrap">
        {s.repo_url ? <a className="badge badge-ok" href={s.repo_url} target="_blank" rel="noreferrer" title={s.repo_name ?? ""}><Icon name="github" size={12} /> pushed</a>
          : <span className="badge badge-ok">pushed</span>}
        {s.score && <span className={`badge mono ${s.test_status === "success" ? "badge-ok" : "badge-warn"}`} title="Latest Agora run">{s.score}</span>}
      </div>;
    case "queued": return <span className="badge badge-lapis badge-dot">pushing…</span>;
    case "error":
      return <div className="row row-wrap"><span className="badge badge-ko" title={s.repo_error ?? ""}>push failed</span>
        <button className="btn btn-ghost btn-sm" onClick={retry}><Icon name="refresh" /> Retry</button></div>;
    default: return <span className="mute small">{s.submitted_at ? "–" : "after submission"}</span>;
  }
}

function ExamEditor({ initial, groups, onClose, onDone }: { initial: ExamFull | null; groups: Group[]; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({
    title: initial?.title ?? "", slug: initial?.slug ?? "", instructions: initial?.instructions ?? "",
    opens: toLocalInput(initial?.opens_at), closes: toLocalInput(initial?.closes_at), minutes: initial?.minutes ?? 120,
    file: Object.keys(initial?.files ?? {})[0] ?? "main.c", starter: Object.values(initial?.files ?? {})[0] ?? "",
    published: initial?.status === "published", compiler: initial?.compiler ?? false,
  });
  const [sel, setSel] = useState<number[]>(initial?.groups ?? []);
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      slug: f.slug, title: f.title, instructions: f.instructions, opens_at: fromLocalInput(f.opens), closes_at: fromLocalInput(f.closes),
      minutes: Number(f.minutes), groups: sel, status: f.published ? "published" : "draft", files: f.file.trim() ? { [f.file.trim()]: f.starter } : {},
      compiler: f.compiler,
    };
    try {
      if (initial) await api.put(`/api/exams/${initial.id}`, body);
      else await api.post("/api/exams", body);
      toast("Exam saved", "ok"); onDone(); onClose();
    } catch (err) { setError(errorText(err)); }
  }

  return (
    <Drawer title={initial ? "Edit exam" : "New exam"} subtitle="Students only see the subject once they start." onClose={onClose}
      footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button><button className="btn btn-gold" form="exam-form">Save</button></>}>
      <form id="exam-form" className="stack" onSubmit={submit}>
        {error && <Alert tone="ko">{error}</Alert>}
        <label className="field"><span>Title</span><input className="input" required value={f.title}
          onChange={(e) => setF({ ...f, title: e.target.value, slug: initial ? f.slug : slugify(e.target.value) })} /></label>
        <label className="field"><span>Slug</span><input className="input input-mono" required value={f.slug} onChange={(e) => setF({ ...f, slug: e.target.value })} /></label>
        <div className="field"><span>Opens</span><DateTimeInput value={f.opens} required defaultTime="09:00" onChange={(v) => setF({ ...f, opens: v })} /></div>
        <div className="field"><span>Closes</span><DateTimeInput value={f.closes} required defaultTime="12:00" onChange={(v) => setF({ ...f, closes: v })} /></div>
        <label className="field"><span>Duration once started (minutes)</span><input className="input" type="number" min={5} max={600} value={f.minutes} onChange={(e) => setF({ ...f, minutes: Number(e.target.value) })} /></label>
        <div className="field"><span>Given to</span><div className="chips">
          {groups.filter((g) => g.kind === "students").map((g) => (
            <button type="button" key={g.id} className="chip-toggle" aria-pressed={sel.includes(g.id)}
              onClick={() => setSel(sel.includes(g.id) ? sel.filter((x) => x !== g.id) : [...sel, g.id])}>{g.slug}</button>
          ))}</div></div>
        <label className="field"><span>Subject (Markdown)</span><textarea className="textarea input-mono" style={{ minHeight: 160 }} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} /></label>
        <div className="field"><span>Starter file</span>
          <input className="input input-mono" value={f.file} onChange={(e) => setF({ ...f, file: e.target.value })} placeholder="main.c" />
          <textarea className="textarea input-mono" value={f.starter} onChange={(e) => setF({ ...f, starter: e.target.value })} placeholder="#include <unistd.h>" /></div>
        <label className="check"><input type="checkbox" checked={f.compiler} onChange={(e) => setF({ ...f, compiler: e.target.checked })} /> Compiler: students can compile (gcc -Wall -Wextra) and run their C files, with valgrind if they want, in a sandbox</label>
        <label className="check"><input type="checkbox" checked={f.published} onChange={(e) => setF({ ...f, published: e.target.checked })} /> Published (visible to the students of these groups)</label>
      </form>
    </Drawer>
  );
}

const KIND_LABEL: Record<string, string> = {
  start: "started", blur: "left the window", hidden: "hid the tab", "fullscreen-exit": "left full screen", paste: "pasted",
  offline: "lost connection", online: "back online", submit: "submitted", "auto-submit": "auto-submitted", heartbeat: "heartbeat", run: "ran the code",
};

export function ExamBoard() {
  const { id } = useParams();
  const [data, setData] = useState<{ now: number; sessions: SessionRow[] } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState("");
  const load = () => api.get<typeof data>(`/api/exams/${id}/sessions`).then(setData, (e) => setError(errorText(e)));
  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [id]);
  const totals = useMemo(() => ({
    started: data?.sessions.length ?? 0,
    submitted: data?.sessions.filter((s) => s.submitted_at).length ?? 0,
    flagged: data?.sessions.filter((s) => s.flags > 0).length ?? 0,
  }), [data]);

  return (
    <div className="page">
      <Link to="/exams" className="btn btn-ghost btn-sm" style={{ marginTop: 12 }}><Icon name="arrowLeft" /> Exams</Link>
      <div className="page-head" style={{ marginTop: 10 }}>
        <div className="grow"><div className="eyebrow">Proctoring · live</div><h1>Exam board</h1>
          <p>{totals.started} started · {totals.submitted} submitted · {totals.flagged} flagged. Refreshes every 5 seconds.
            Each submission is pushed to its own private repository in the exam's GitHub team, ready for Agora.</p></div>
        <a className="btn" href={`/api/exams/${id}/export`}><Icon name="upload" /> Download submissions (ZIP)</a>
      </div>
      {error && <Alert tone="ko">{error}</Alert>}
      {!data ? <div className="empty"><Spinner /></div> : !data.sessions.length ? <div className="card"><Empty title="Nobody has started yet" /></div> : (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Student</th><th>State</th><th>Flags</th><th>Last saved</th><th>Seen</th><th>GitHub · tests</th><th className="shrink" /></tr></thead>
            <tbody>
              {data.sessions.map((s) => {
                const left = s.ends_at - data.now;
                const stale = !s.submitted_at && s.last_seen && data.now - s.last_seen > 75;
                return [
                  <tr key={s.id}>
                    <td><div className="person"><Avatar first={s.first_name} last={s.last_name} github={s.github_login} size={30} /><div><b>{fullName(s)}</b><span>{s.username}</span></div></div></td>
                    <td>{s.submitted_at ? <span className="badge badge-ok">submitted {ago(s.submitted_at)}</span>
                      : left > 0 ? <span className="badge badge-lapis badge-dot">{Math.ceil(left / 60)} min left</span> : <span className="badge badge-warn">time up</span>}</td>
                    <td>{s.flags ? <span className="badge badge-ko">{s.flags}</span> : <span className="mute small">0</span>}</td>
                    <td className="small mute">{ago(s.saved_at)}</td>
                    <td>{stale ? <span className="badge badge-warn">no signal {ago(s.last_seen)}</span> : <span className="small mute">{ago(s.last_seen)}</span>}</td>
                    <td><RepoCell s={s} examId={id} onPushed={load} /></td>
                    <td className="shrink"><button className="btn btn-ghost btn-sm" onClick={() => setOpen(open === s.id ? null : s.id)}>Timeline</button></td>
                  </tr>,
                  open === s.id && (
                    <tr key={`${s.id}-ev`}><td colSpan={7}>
                      <div className="stack-s">{s.events.filter((e) => e.kind !== "heartbeat").map((e, i) => (
                        <div key={i} className="row small">
                          <span className="mono mute" style={{ width: 90 }}>{new Date(e.at * 1000).toLocaleTimeString("en-GB")}</span>
                          <span style={{ color: ["blur", "hidden", "fullscreen-exit", "paste", "offline"].includes(e.kind) ? "var(--ko)" : undefined }}>{KIND_LABEL[e.kind] ?? e.kind}</span>
                          {e.detail && <span className="mute">{e.detail}</span>}
                        </div>
                      ))}</div>
                    </td></tr>
                  ),
                ];
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
