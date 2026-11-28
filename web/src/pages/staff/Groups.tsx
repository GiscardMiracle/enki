import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Icon } from "../../components/Icon";
import { Alert, Avatar, Confirm, Drawer, Empty, Spinner, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { ago, fullName } from "../../lib/format";
import type { Group, Member } from "../../lib/types";

interface Payload { groups: Group[]; catalog: Record<string, string> }
type Candidate = Pick<Member, "id" | "username" | "first_name" | "last_name" | "github_login">;

export default function Groups() {
  const { can } = useAuth();
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<null | { mode: "create"; kind: Group["kind"] } | { mode: "edit"; id: number }>(null);
  const manage = can("groups.manage");

  const load = () => api.get<Payload>("/api/groups").then(setData, (e) => setError(errorText(e)));
  useEffect(() => { load(); }, []);

  const students = data?.groups.filter((g) => g.kind === "students") ?? [];
  const staff = data?.groups.filter((g) => g.kind === "staff") ?? [];
  const current = open?.mode === "edit" ? data?.groups.find((g) => g.id === open.id) : undefined;

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Administration</div>
          <h1>Groups</h1>
          <p>Groups open the gates. Student groups receive assignments; staff groups carry permissions, optionally limited to some promotions.</p>
        </div>
      </div>
      {error && <Alert tone="ko">{error}</Alert>}
      {!data ? <div className="empty"><Spinner /></div> : (
        <div className="stack" style={{ gap: 36 }}>
          <Section title="Student groups" hint="One per promotion, e.g. students-2031." kind="students" groups={students}
            catalog={data.catalog} manage={manage} all={data.groups}
            onCreate={() => setOpen({ mode: "create", kind: "students" })} onOpen={(id) => setOpen({ mode: "edit", id })} />
          <Section title="Staff groups" hint="Evaluators, administrators… each with its own permissions." kind="staff" groups={staff}
            catalog={data.catalog} manage={manage} all={data.groups}
            onCreate={() => setOpen({ mode: "create", kind: "staff" })} onOpen={(id) => setOpen({ mode: "edit", id })} />
        </div>
      )}
      {open?.mode === "create" && data && (
        <GroupDrawer kind={open.kind} catalog={data.catalog} all={data.groups} onClose={() => setOpen(null)} onDone={load} />
      )}
      {open?.mode === "edit" && current && data && (
        <GroupDrawer group={current} kind={current.kind} catalog={data.catalog} all={data.groups} onClose={() => setOpen(null)} onDone={load} />
      )}
    </div>
  );
}

function Section({ title, hint, kind, groups, catalog, all, manage, onCreate, onOpen }: {
  title: string; hint: string; kind: Group["kind"]; groups: Group[]; catalog: Record<string, string>; all: Group[];
  manage: boolean; onCreate: () => void; onOpen: (id: number) => void;
}) {
  const names = Object.fromEntries(all.map((g) => [g.id, g.slug]));
  return (
    <section>
      <div className="row" style={{ marginBottom: 14 }}>
        <div className="grow">
          <h2 style={{ fontSize: 18 }}>{title}</h2>
          <p className="mute small" style={{ marginTop: 2 }}>{hint}</p>
        </div>
        {manage && <button className="btn btn-sm" onClick={onCreate}><Icon name="plus" /> New {kind === "staff" ? "staff" : "student"} group</button>}
      </div>
      {!groups.length ? (
        <div className="card"><Empty title={`No ${kind === "staff" ? "staff" : "student"} group yet`} /></div>
      ) : (
        <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))" }}>
          {groups.map((g) => (
            <button key={g.id} className="card card-pad framed" onClick={() => onOpen(g.id)}
              style={{ textAlign: "left", display: "grid", gap: 12, cursor: "pointer", color: "inherit", font: "inherit" }}>
              <div className="row">
                <span className={`badge ${kind === "staff" ? "badge-gold" : "badge-lapis"}`}>{g.slug}</span>
                <div className="grow" />
                <span className="mute small"><b style={{ color: "var(--ink)", fontSize: 15 }}>{g.members}</b> member{g.members === 1 ? "" : "s"}</span>
              </div>
              <div>
                <h3 style={{ fontSize: 17 }}>{g.name}</h3>
                {g.description && <p className="mute small" style={{ marginTop: 4 }}>{g.description}</p>}
              </div>
              {kind === "staff" && (
                <div className="chips">
                  {g.permissions.length ? g.permissions.map((p) => <span key={p} className="badge" title={catalog[p]}>{p}</span>)
                    : <span className="mute small">No permission: members can only look around.</span>}
                </div>
              )}
              {kind === "staff" && (
                <p className="mute small">Scope: {g.scope.length ? g.scope.map((s) => names[s]).join(", ") : "every student group"}</p>
              )}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function GroupDrawer({ group, kind, catalog, all, onClose, onDone }: {
  group?: Group; kind: Group["kind"]; catalog: Record<string, string>; all: Group[]; onClose: () => void; onDone: () => void;
}) {
  const toast = useToast();
  const { me, can } = useAuth();
  const [tab, setTab] = useState<"members" | "settings">(group ? "members" : "settings");
  const [f, setF] = useState({ slug: group?.slug ?? (kind === "students" ? "students-" : ""), name: group?.name ?? "", description: group?.description ?? "" });
  const [perms, setPerms] = useState<string[]>(group?.permissions ?? []);
  const [scope, setScope] = useState<number[]>(group?.scope ?? []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const manage = can("groups.manage");
  const mine = new Set(me?.permissions ?? []);
  const isOwner = me?.role === "owner";

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body = { ...f, ...(kind === "staff" ? { permissions: perms, scope } : {}) };
    try {
      if (group) await api.patch(`/api/groups/${group.id}`, body);
      else await api.post("/api/groups", { ...body, kind });
      toast(group ? "Group saved" : "Group created", "ok");
      onDone();
      if (!group) onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer
      title={group ? group.name : kind === "staff" ? "New staff group" : "New student group"}
      subtitle={group ? <span className="mono">{group.slug}</span> : undefined}
      onClose={onClose}
      footer={tab === "settings" && manage ? <>
        {group && <button className="btn btn-danger" style={{ marginRight: "auto" }} onClick={() => setConfirmDelete(true)}><Icon name="trash" /> Delete</button>}
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-gold" form="group-form" disabled={busy}>{busy && <span className="spinner" />} {group ? "Save" : "Create group"}</button>
      </> : undefined}
    >
      {group && (
        <div className="seg" style={{ marginBottom: 22 }}>
          <button aria-pressed={tab === "members"} onClick={() => setTab("members")}>Members · {group.members}</button>
          <button aria-pressed={tab === "settings"} onClick={() => setTab("settings")}>Settings</button>
        </div>
      )}
      {tab === "members" && group ? <Members group={group} manage={manage} onChange={onDone} /> : (
        <form id="group-form" className="stack" onSubmit={save}>
          {error && <Alert tone="ko">{error}</Alert>}
          <label className="field"><span>Name</span><input className="input" required autoFocus value={f.name} disabled={!manage}
            onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={kind === "staff" ? "Evaluators" : "Promotion 2031"} /></label>
          <label className="field"><span>Slug</span><input className="input input-mono" required value={f.slug} disabled={!manage}
            onChange={(e) => setF({ ...f, slug: e.target.value.toLowerCase() })} /><small>Lowercase letters, digits and dashes. Used in CSV imports.</small></label>
          <label className="field"><span>Description</span><textarea className="textarea" value={f.description} disabled={!manage}
            onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
          {kind === "staff" && (
            <>
              <div className="field">
                <span>Permissions</span>
                <div className="perm-list">
                  {Object.entries(catalog).map(([p, label]) => {
                    const allowed = manage && (isOwner || mine.has(p));
                    return (
                      <label key={p} className={`perm ${allowed ? "" : "disabled"}`} title={allowed ? undefined : "You can only grant permissions you hold."}>
                        <span className="check"><input type="checkbox" disabled={!allowed} checked={perms.includes(p)}
                          onChange={(e) => setPerms(e.target.checked ? [...perms, p] : perms.filter((x) => x !== p))} /></span>
                        <div className="grow"><div>{label}</div><code>{p}</code></div>
                      </label>
                    );
                  })}
                </div>
              </div>
              <div className="field">
                <span>Works on</span>
                <div className="chips">
                  {all.filter((g) => g.kind === "students").map((g) => (
                    <button type="button" key={g.id} className="chip-toggle" aria-pressed={scope.includes(g.id)} disabled={!manage}
                      onClick={() => setScope(scope.includes(g.id) ? scope.filter((x) => x !== g.id) : [...scope, g.id])}>{g.slug}</button>
                  ))}
                </div>
                <small>{scope.length ? "Members only see these promotions." : "No promotion selected: members see every promotion."}</small>
              </div>
            </>
          )}
        </form>
      )}
      {confirmDelete && group && (
        <Confirm title={`Delete ${group.slug}?`} danger action="Delete group"
          body={`Its ${group.members} member(s) lose the access this group gives. Accounts are kept.`}
          onClose={() => setConfirmDelete(false)}
          onConfirm={() => api.del(`/api/groups/${group.id}`).then(
            () => { toast("Group deleted", "ok"); onDone(); onClose(); },
            (e) => toast(errorText(e), "ko"),
          )} />
      )}
    </Drawer>
  );
}

function Members({ group, manage, onChange }: { group: Group; manage: boolean; onChange: () => void }) {
  const toast = useToast();
  const [members, setMembers] = useState<Member[] | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [adding, setAdding] = useState(false);
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<number[]>([]);

  const load = () => {
    api.get<Member[]>(`/api/groups/${group.id}/members`).then(setMembers, (e) => toast(errorText(e), "ko"));
    if (manage) api.get<Candidate[]>(`/api/groups/${group.id}/candidates`).then(setCandidates, () => undefined);
  };
  useEffect(load, [group.id]);

  const filtered = useMemo(() => {
    const n = q.trim().toLowerCase();
    return candidates.filter((c) => !n || [c.username, fullName(c), c.github_login ?? ""].some((s) => s.toLowerCase().includes(n)));
  }, [candidates, q]);

  async function add() {
    try {
      const r = await api.post<{ added: number }>(`/api/groups/${group.id}/members`, { user_ids: picked });
      toast(`${r.added} member${r.added === 1 ? "" : "s"} added`, "ok");
      setPicked([]); setAdding(false); setQ("");
      load(); onChange();
    } catch (e) {
      toast(errorText(e), "ko");
    }
  }

  async function remove(m: Member) {
    try {
      await api.post(`/api/groups/${group.id}/members/remove`, { user_ids: [m.id] });
      toast(`${m.username} removed`, "ok");
      load(); onChange();
    } catch (e) {
      toast(errorText(e), "ko");
    }
  }

  if (!members) return <div className="empty"><Spinner /></div>;

  return (
    <div className="stack">
      {manage && !adding && (
        <button className="btn btn-gold" onClick={() => setAdding(true)} disabled={!candidates.length}>
          <Icon name="plus" /> {candidates.length ? "Add members" : "Everyone eligible is already here"}
        </button>
      )}
      {adding && (
        <div className="card" style={{ overflow: "hidden" }}>
          <div className="toolbar">
            <div className="search" style={{ maxWidth: "none" }}><Icon name="search" />
              <input className="input" autoFocus placeholder="Search accounts…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <button className="btn btn-sm" onClick={() => setPicked(Array.from(new Set([...picked, ...filtered.map((c) => c.id)])))}>Select shown</button>
          </div>
          <div style={{ maxHeight: 300, overflowY: "auto" }}>
            {filtered.map((c) => (
              <label key={c.id} className="perm">
                <span className="check"><input type="checkbox" checked={picked.includes(c.id)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, c.id] : picked.filter((x) => x !== c.id))} /></span>
                <div className="person grow"><Avatar first={c.first_name} last={c.last_name} github={c.github_login} size={28} />
                  <div><b>{fullName(c)}</b><span>{c.username}</span></div></div>
              </label>
            ))}
            {!filtered.length && <p className="mute small" style={{ padding: 16 }}>No match.</p>}
          </div>
          <div className="drawer-foot" style={{ padding: "12px 16px" }}>
            <button className="btn btn-ghost btn-sm" onClick={() => { setAdding(false); setPicked([]); }}>Cancel</button>
            <button className="btn btn-gold btn-sm" disabled={!picked.length} onClick={add}>Add {picked.length || ""}</button>
          </div>
        </div>
      )}
      {!members.length ? <Empty title="Nobody here yet">Members gain access as soon as they are added.</Empty> : (
        <div className="stack-s">
          {members.map((m) => (
            <div key={m.id} className="row" style={{ padding: "8px 4px", borderBottom: "1px solid var(--line)" }}>
              <div className="person grow"><Avatar first={m.first_name} last={m.last_name} github={m.github_login} />
                <div style={{ minWidth: 0 }}><b>{fullName(m)}</b><span>{m.username}{m.github_login ? ` · @${m.github_login}` : ""}</span></div></div>
              <span className="mute small nowrap">{ago(m.added_at)}</span>
              {manage && <button className="btn btn-ghost btn-icon btn-sm" title="Remove from group" aria-label={`Remove ${m.username}`} onClick={() => remove(m)}><Icon name="close" /></button>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
