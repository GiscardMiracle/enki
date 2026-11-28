import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon } from "../../components/Icon";
import { Markdown } from "../../components/Markdown";
import { Alert, Avatar, Confirm, Empty, Spinner, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { ago, fullDate, fullName } from "../../lib/format";
import type { AssignmentDetail as Detail, Group, RepoState } from "../../lib/types";
import { AssignmentEditor } from "./Assignments";
import DefenseTab from "./DefenseTab";

const STATE: Record<RepoState, [string, string]> = {
  queued: ["badge", "creating…"],
  invited: ["badge badge-gold badge-dot", "invitation sent"],
  active: ["badge badge-ok badge-dot", "joined"],
  locked: ["badge badge-lapis badge-dot", "read-only"],
  error: ["badge badge-ko badge-dot", "error"],
  "no-github": ["badge badge-warn badge-dot", "no GitHub username"],
};

export default function AssignmentDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const [a, setA] = useState<Detail | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"repos" | "instructions" | "defense">("repos");
  const [editing, setEditing] = useState(false);
  const [confirm, setConfirm] = useState<null | "publish" | "lock" | "unlock" | "archive" | "delete">(null);
  const [q, setQ] = useState("");
  const [tests, setTests] = useState<Record<string, { status: string; score: string | null; finished_at: number }>>({});
  const manage = can("assignments.manage");

  const load = useCallback(() => api.get<Detail>(`/api/assignments/${id}`).then(setA, (e) => setError(errorText(e))), [id]);
  useEffect(() => {
    load();
    api.get<{ groups: Group[] }>("/api/groups").then((g) => setGroups(g.groups), () => undefined);
    api.get<typeof tests>(`/api/assignments/${id}/results`).then(setTests, () => undefined);
  }, [load, id]);
  // Follow provisioning live while GitHub work is queued.
  useEffect(() => {
    if (!a?.pending_tasks) return;
    const t = setTimeout(load, 2500);
    return () => clearTimeout(t);
  }, [a, load]);

  const names = useMemo(() => Object.fromEntries(groups.map((g) => [g.id, g.slug])), [groups]);
  const repos = useMemo(() => {
    const n = q.trim().toLowerCase();
    return (a?.repos ?? []).filter((r) => !n || [r.username, fullName(r), r.github_login ?? "", r.name].some((s) => s.toLowerCase().includes(n)));
  }, [a, q]);

  if (error) return <div className="page"><Alert tone="ko">{error}</Alert></div>;
  if (!a) return <div className="page"><div className="empty"><Spinner /></div></div>;

  const act = async (path: string, done: string) => {
    try {
      await api.post(`/api/assignments/${a.id}/${path}`);
      toast(done, "ok");
      load();
    } catch (e) {
      toast(errorText(e), "ko");
    }
  };

  const counts = a.repos.reduce<Record<string, number>>((m, r) => ({ ...m, [r.state]: (m[r.state] ?? 0) + 1 }), {});
  const missing = a.status === "published" && (!a.starts_at || a.starts_at * 1000 <= Date.now()) ? a.students - a.repos.length : 0;

  return (
    <div className="page">
      <Link to="/assignments" className="btn btn-ghost btn-sm" style={{ marginTop: 12 }}><Icon name="arrowLeft" /> Assignments</Link>
      <div className="page-head" style={{ marginTop: 10 }}>
        <div className="grow">
          <div className="row row-wrap" style={{ gap: 8, marginBottom: 10 }}>
            <span className={a.status === "published" ? "badge badge-gold" : "badge"}>{a.status}</span>
            {a.status === "published" && <Countdown due={a.due_at} locked={!!a.locked_at} />}
            {a.locked_at && <span className="badge badge-lapis"><Icon name="lock" size={12} /> read-only since {ago(a.locked_at)}</span>}
          </div>
          <h1>{a.title}</h1>
          {a.summary && <p>{a.summary}</p>}
        </div>
        {manage && (
          <div className="row row-wrap">
            <button className="btn btn-danger" title="Delete" onClick={() => setConfirm("delete")}><Icon name="trash" /></button>
            {a.status === "published" && (a.locked_at
              ? <button className="btn" onClick={() => setConfirm("unlock")}><Icon name="key" /> Unlock</button>
              : <button className="btn" onClick={() => setConfirm("lock")}><Icon name="lock" /> Lock now</button>)}
            {a.status === "published" && <button className="btn" onClick={() => act("sync", "Sync queued")}><Icon name="refresh" /> Sync</button>}
            {a.status === "published" && <button className="btn btn-ghost" onClick={() => setConfirm("archive")}>Archive</button>}
            <button className="btn" onClick={() => setEditing(true)}><Icon name="edit" /> Edit</button>
            {a.status === "draft" && <button className="btn btn-gold" onClick={() => setConfirm("publish")}><Icon name="sparkle" /> Publish</button>}
          </div>
        )}
      </div>

      <div style={{ display: "grid", gap: 20, gridTemplateColumns: "minmax(0, 1fr) 300px", alignItems: "start" }} className="detail-grid">
        <div className="card" style={{ overflow: "hidden" }}>
          <div className="toolbar">
            <div className="seg">
              <button aria-pressed={tab === "repos"} onClick={() => setTab("repos")}>Repositories · {a.repos.length}</button>
              <button aria-pressed={tab === "defense"} onClick={() => setTab("defense")}>Defense</button>
              <button aria-pressed={tab === "instructions"} onClick={() => setTab("instructions")}>Instructions</button>
            </div>
            {tab === "repos" && a.repos.length > 0 && (
              <div className="search" style={{ marginLeft: "auto" }}><Icon name="search" />
                <input className="input" placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            )}
          </div>
          {tab === "defense" ? <DefenseTab aid={a.id} /> : tab === "instructions" ? (
            <div className="card-pad">{a.description ? <Markdown source={a.description} /> : <Empty title="No instructions written" />}</div>
          ) : a.status === "draft" ? (
            <Empty title="Not published yet">Publishing creates the secret team <code>{a.team_slug ?? `…-${a.slug}`}</code> and invites every student of {a.groups.map((g) => names[g]).join(", ")} to their own repository.</Empty>
          ) : !a.repos.length ? (
            <Empty title={a.starts_at && a.starts_at * 1000 > Date.now() ? `Opens ${fullDate(a.starts_at)}` : "Repositories are being prepared"}>
              {a.starts_at && a.starts_at * 1000 > Date.now() ? "Repositories are created when the assignment opens." : "This page refreshes by itself."}
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Student</th><th>Repository</th><th>State</th><th>Last tests</th><th className="shrink" /></tr></thead>
                <tbody>
                  {repos.map((r) => (
                    <tr key={r.id}>
                      <td><div className="person"><Avatar first={r.first_name} last={r.last_name} github={r.github_login} />
                        <div style={{ minWidth: 0 }}><b>{fullName(r)}</b><span>{r.github_login ? `@${r.github_login}` : r.username}</span></div></div></td>
                      <td className="mono small">{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.name}</a> : <span className="mute">{r.name}</span>}</td>
                      <td>
                        <span className={STATE[r.state][0]}>{r.state === "queued" && <span className="spinner" style={{ width: 10, height: 10 }} />}{STATE[r.state][1]}</span>
                        {r.error && <div className="small" style={{ color: "var(--ko)", marginTop: 4, maxWidth: 360 }}>{r.error}</div>}
                      </td>
                      <td className="nowrap">{tests[r.id] ? <span className={`badge ${tests[r.id].status === "success" ? "badge-ok" : "badge-warn"}`} title={`Agora · ${ago(tests[r.id].finished_at)}`}>{tests[r.id].score ?? tests[r.id].status}</span> : <span className="mute small">—</span>}</td>
                      <td className="shrink">{manage && r.state === "error" && <button className="btn btn-sm" onClick={() => act(`repos/${r.id}/retry`, "Retry queued")}><Icon name="refresh" /> Retry</button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <aside className="stack">
          <div className="card card-pad framed stack">
            <span className="label">Details</span>
            <dl className="kv">
              <dt>Opens</dt><dd>{a.starts_at ? fullDate(a.starts_at) : "on publish"}</dd>
              <dt>Deadline</dt><dd>{fullDate(a.due_at)}</dd>
              <dt>At deadline</dt><dd>{a.lock_at_due ? "read-only" : "stays writable"}</dd>
              <dt>Groups</dt><dd className="chips">{a.groups.map((g) => <span key={g} className="badge badge-lapis">{names[g] ?? g}</span>)}</dd>
              <dt>Template</dt><dd className="mono small">{a.template_repo || "—"}</dd>
              <dt>Team</dt><dd className="mono small">{a.team_url ? <a href={a.team_url} target="_blank" rel="noreferrer">{a.team_slug}</a> : "—"}</dd>
            </dl>
          </div>
          {a.status === "published" && (
            <div className="card card-pad stack-s">
              <span className="label">Students · {a.students}</span>
              {([["active", "joined"], ["invited", "invitation pending"], ["locked", "read-only"], ["queued", "being created"], ["no-github", "no GitHub username"], ["error", "errors"]] as [RepoState, string][])
                .filter(([k]) => counts[k]).map(([k, label]) => (
                  <div key={k} className="row"><span className={STATE[k][0]}>{counts[k]}</span><span className="small mute">{label}</span></div>
                ))}
              {missing > 0 && <div className="row"><span className="badge">{missing}</span><span className="small mute">waiting for the next sync</span></div>}
              {a.pending_tasks > 0 && <div className="row small mute"><Spinner /> {a.pending_tasks} GitHub operation{a.pending_tasks > 1 ? "s" : ""} queued</div>}
            </div>
          )}
          {a.team_error && <Alert tone="ko">Team: {a.team_error}</Alert>}
        </aside>
      </div>

      {editing && <AssignmentEditor initial={a as never} groups={groups} prefix={a.prefix}
        onClose={() => setEditing(false)} onSaved={() => load()} />}
      {confirm === "publish" && (
        <Confirm title="Publish this assignment?" action="Publish"
          body={<>ENKI creates the secret team and one private repository per student of {a.groups.map((g) => names[g]).join(", ")}, and invites each student to theirs.{a.starts_at && a.starts_at * 1000 > Date.now() ? ` Repositories are created when it opens (${fullDate(a.starts_at)}).` : ""}</>}
          onClose={() => setConfirm(null)} onConfirm={() => act("publish", "Published: GitHub work started")} />
      )}
      {confirm === "lock" && <Confirm title="Switch every repository to read-only?" action="Lock now" onClose={() => setConfirm(null)}
        body="Students keep read access but can no longer push." onConfirm={() => act("lock", "Locking queued")} />}
      {confirm === "unlock" && <Confirm title="Give push access back?" action="Unlock" onClose={() => setConfirm(null)}
        body="Students can push again. If the deadline is past, the automatic lock will not fire again unless you move the deadline." onConfirm={() => act("unlock", "Unlocking queued")} />}
      {confirm === "archive" && <Confirm title="Archive this assignment?" action="Archive" onClose={() => setConfirm(null)}
        body="It leaves the published list and stops syncing. GitHub repositories are kept." onConfirm={() => act("archive", "Archived")} />}
      {confirm === "delete" && <DeleteAssignment a={a} onClose={() => setConfirm(null)} onDone={() => nav("/assignments")} />}
    </div>
  );
}

/** Deleting is final and, unless asked otherwise, also removes the repositories and the team on GitHub: the slug must be typed. */
function DeleteAssignment({ a, onClose, onDone }: { a: Detail; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const onGithub = a.status !== "draft" || a.repos.length > 0 || !!a.team_slug;
  const [keep, setKeep] = useState(false);
  const [typed, setTyped] = useState("");
  const n = a.repos.length;
  return (
    <Confirm title={onGithub ? `Delete ${a.title}?` : "Delete this draft?"} action="Delete for good" danger onClose={onClose}
      disabled={onGithub && typed.trim() !== a.slug}
      body={!onGithub ? "Nothing was created on GitHub yet." : (
        <div className="stack-s">
          <p>
            The assignment, its defense (slots, grades) and its test results are removed from ENKI
            {keep ? "." : <>, and on GitHub {n > 0 && <><b>{n === 1 ? "its repository" : `its ${n} repositories`}</b>, with the students' code, and </>}its team <span className="mono" style={{ whiteSpace: "nowrap" }}>{a.team_slug ?? `${a.prefix}-${a.slug}`}</span>.</>}
            {" "}This cannot be undone.
          </p>
          <label className="check"><input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
            Keep the repositories and the team on GitHub</label>
          <label className="field"><span>Type <span className="mono" style={{ textTransform: "none", letterSpacing: 0 }}>{a.slug}</span> to confirm</span>
            <input className="input input-mono" autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} /></label>
        </div>
      )}
      onConfirm={() => api.del<{ github_deleted: number }>(`/api/assignments/${a.id}${keep ? "?keep_github=true" : ""}`).then((r) => {
        toast(keep || !onGithub ? "Assignment deleted" : `Deleted · ${r.github_deleted} GitHub repositor${r.github_deleted === 1 ? "y is" : "ies are"} being removed`, "ok");
        onDone();
      }, (e) => toast(errorText(e), "ko"))} />
  );
}
