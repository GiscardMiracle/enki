import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon } from "../../components/Icon";
import { Markdown } from "../../components/Markdown";
import { Alert, Drawer, Empty, Spinner, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fromLocalInput, fullDate, slugify, toLocalInput } from "../../lib/format";
import type { Assignment, Group } from "../../lib/types";

interface ListPayload { assignments: Assignment[]; github: { org: string; configured: boolean; prefix: string } }

const STATUS_BADGE = { draft: "badge", published: "badge badge-gold", archived: "badge" } as const;

export default function Assignments() {
  const { can } = useAuth();
  const [data, setData] = useState<ListPayload | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [tab, setTab] = useState<"current" | "drafts" | "archived">("current");
  const nav = useNavigate();

  const load = () => api.get<ListPayload>("/api/assignments").then(setData, (e) => setError(errorText(e)));
  useEffect(() => {
    load();
    api.get<{ groups: Group[] }>("/api/groups").then((g) => setGroups(g.groups), () => undefined);
  }, []);

  const names = useMemo(() => Object.fromEntries(groups.map((g) => [g.id, g.slug])), [groups]);
  const shown = (data?.assignments ?? []).filter((a) =>
    tab === "current" ? a.status === "published" : tab === "drafts" ? a.status === "draft" : a.status === "archived");

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Teaching</div>
          <h1>Assignments</h1>
          <p>Each published assignment gets a secret GitHub team and one private repository per student, locked to read-only at the deadline.</p>
        </div>
        {can("assignments.manage") && <button className="btn btn-gold" onClick={() => setCreating(true)}><Icon name="plus" /> New assignment</button>}
      </div>
      {error && <Alert tone="ko">{error}</Alert>}
      {data && !data.github.configured && (
        <div style={{ marginBottom: 20 }}>
          <Alert tone="gold" icon="github">
            The GitHub App is not configured yet: drafts work, but publishing needs it.{" "}
            {can("integrations.manage") && <Link to="/integrations">Set it up</Link>}
          </Alert>
        </div>
      )}
      <div className="seg" style={{ marginBottom: 18 }}>
        {(["current", "drafts", "archived"] as const).map((t) => (
          <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>{t === "current" ? "Published" : t === "drafts" ? "Drafts" : "Archived"}</button>
        ))}
      </div>
      {!data ? <div className="empty"><Spinner /></div> : !shown.length ? (
        <div className="card"><Empty title={tab === "drafts" ? "No draft" : tab === "archived" ? "Nothing archived" : "No published assignment"}>
          {tab === "current" ? "Create an assignment, check it as a draft, then publish it to its promotions." : undefined}
        </Empty></div>
      ) : (
        <div className="a-grid">
          {shown.map((a) => {
            const total = a.students || 1;
            const ok = (a.repos.active ?? 0) + (a.repos.locked ?? 0);
            const inv = a.repos.invited ?? 0;
            const bad = (a.repos.error ?? 0) + (a.repos["no-github"] ?? 0);
            return (
              <button key={a.id} className="card a-card framed" style={{ textAlign: "left", font: "inherit", cursor: "pointer" }} onClick={() => nav(`/assignments/${a.id}`)}>
                <div className="row">
                  <span className={STATUS_BADGE[a.status]}>{a.status}</span>
                  <div className="grow" />
                  {a.status === "published" && <Countdown due={a.due_at} locked={!!a.locked_at} />}
                </div>
                <div>
                  <h3>{a.title}</h3>
                  {a.summary && <p className="mute small" style={{ marginTop: 6 }}>{a.summary}</p>}
                </div>
                <div className="chips">{a.groups.map((g) => <span key={g} className="badge badge-lapis">{names[g] ?? g}</span>)}</div>
                {a.status === "published" && (
                  <div className="stack-s">
                    <div className="progress" aria-hidden="true">
                      <span style={{ width: `${(ok / total) * 100}%`, background: "var(--ok)" }} />
                      <span style={{ width: `${(inv / total) * 100}%`, background: "var(--gold)" }} />
                      <span style={{ width: `${(bad / total) * 100}%`, background: "var(--ko)" }} />
                    </div>
                    <span className="mute small">{ok} joined · {inv} invited{bad ? ` · ${bad} need attention` : ""} · {a.students} students</span>
                  </div>
                )}
                <span className="mute small mono">{data.github.prefix}-{a.slug}-*</span>
              </button>
            );
          })}
        </div>
      )}
      {creating && <AssignmentEditor groups={groups} prefix={data?.github.prefix ?? "AI-ENKI"} onClose={() => setCreating(false)}
        onSaved={(id) => nav(`/assignments/${id}`)} />}
    </div>
  );
}

export function AssignmentEditor({ initial, groups, prefix, onClose, onSaved }: {
  initial?: Assignment & { description?: string }; groups: Group[]; prefix: string; onClose: () => void; onSaved: (id: number) => void;
}) {
  const toast = useToast();
  const editing = !!initial;
  const published = initial && initial.status !== "draft";
  const [f, setF] = useState({
    title: initial?.title ?? "",
    slug: initial?.slug ?? "",
    summary: initial?.summary ?? "",
    description: initial?.description ?? "",
    starts: toLocalInput(initial?.starts_at),
    due: toLocalInput(initial?.due_at),
    lock: initial ? !!initial.lock_at_due : true,
    template: initial?.template_repo ?? "",
  });
  const [slugTouched, setSlugTouched] = useState(editing);
  const [sel, setSel] = useState<number[]>(initial?.groups ?? []);
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const students = groups.filter((g) => g.kind === "students");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const due = fromLocalInput(f.due);
    if (!due) { setError("Set a deadline."); return; }
    if (!sel.length) { setError("Pick at least one student group."); return; }
    const starts = fromLocalInput(f.starts);
    const body = {
      title: f.title, slug: f.slug, summary: f.summary, description: f.description, due_at: due,
      lock_at_due: f.lock, template_repo: f.template, groups: sel,
      ...(starts ? { starts_at: starts } : editing ? { clear_start: true } : {}),
    };
    setBusy(true);
    setError("");
    try {
      if (editing) {
        await api.patch(`/api/assignments/${initial!.id}`, published ? { ...body, slug: undefined } : body);
        toast("Assignment saved", "ok");
        onSaved(initial!.id);
        onClose();
      } else {
        const r = await api.post<{ id: number }>("/api/assignments", body);
        toast("Draft created", "ok");
        onSaved(r.id);
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer title={editing ? "Edit assignment" : "New assignment"} subtitle={editing ? initial!.title : "Saved as a draft: nothing reaches GitHub or students until you publish."}
      onClose={onClose}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-gold" form="assignment-form" disabled={busy}>{busy && <span className="spinner" />} {editing ? "Save" : "Create draft"}</button>
      </>}>
      <form id="assignment-form" className="stack" onSubmit={submit}>
        {error && <Alert tone="ko">{error}</Alert>}
        <label className="field"><span>Title</span>
          <input className="input" required autoFocus value={f.title} placeholder="my_printf"
            onChange={(e) => setF({ ...f, title: e.target.value, slug: slugTouched ? f.slug : slugify(e.target.value) })} /></label>
        <label className="field"><span>Slug</span>
          <input className="input input-mono" required value={f.slug} disabled={!!published}
            onChange={(e) => { setSlugTouched(true); setF({ ...f, slug: e.target.value.toLowerCase() }); }} />
          <small>Repositories: <code>{prefix}-{f.slug || "slug"}-firstname.lastname</code>{published ? " — fixed once published." : ""}</small></label>
        <label className="field"><span>Summary</span>
          <input className="input" value={f.summary} maxLength={300} placeholder="One line shown on the cards" onChange={(e) => setF({ ...f, summary: e.target.value })} /></label>
        <div className="field">
          <span className="row" style={{ justifyContent: "space-between" }}>Instructions (Markdown)
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPreview(!preview)}><Icon name={preview ? "edit" : "eye"} /> {preview ? "Edit" : "Preview"}</button></span>
          {preview ? <div className="card card-pad" style={{ minHeight: 160 }}><Markdown source={f.description || "_Nothing yet._"} /></div>
            : <textarea className="textarea input-mono" style={{ minHeight: 200 }} value={f.description}
              placeholder={"## Goal\nRecode printf…\n\n## Rules\n- Allowed functions: write, malloc, free"} onChange={(e) => setF({ ...f, description: e.target.value })} />}
        </div>
        <div className="grid-2">
          <label className="field"><span>Opens</span><input className="input" type="datetime-local" value={f.starts} onChange={(e) => setF({ ...f, starts: e.target.value })} />
            <small>Empty: as soon as published.</small></label>
          <label className="field"><span>Deadline</span><input className="input" type="datetime-local" required value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} /></label>
        </div>
        <label className="check"><input type="checkbox" checked={f.lock} onChange={(e) => setF({ ...f, lock: e.target.checked })} /> Switch repositories to read-only at the deadline</label>
        <div className="field"><span>Given to</span>
          {students.length ? (
            <div className="chips">
              {students.map((g) => (
                <button type="button" key={g.id} className="chip-toggle" aria-pressed={sel.includes(g.id)}
                  onClick={() => setSel(sel.includes(g.id) ? sel.filter((x) => x !== g.id) : [...sel, g.id])}>{g.slug}</button>
              ))}
            </div>
          ) : <small>Create a student group first.</small>}
        </div>
        <label className="field"><span>Template repository</span>
          <input className="input input-mono" value={f.template} placeholder="academia-ingenii/my-printf-template" onChange={(e) => setF({ ...f, template: e.target.value })} />
          <small>Optional. Must be marked as a template on GitHub. Empty: each repository starts with a README.</small></label>
        {editing && initial?.starts_at && <p className="mute small">Opened {fullDate(initial.starts_at)}.</p>}
      </form>
    </Drawer>
  );
}
