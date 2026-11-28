import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Icon } from "../../components/Icon";
import { Alert, Avatar, Confirm, CopyLink, Drawer, Empty, Spinner, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { ago, fullName } from "../../lib/format";
import type { Group, InviteResult, Kind, User } from "../../lib/types";

type Filter = "all" | "student" | "staff" | "pending" | "inactive";

export default function Users() {
  const [users, setUsers] = useState<User[] | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [drawer, setDrawer] = useState<null | { mode: "create" } | { mode: "import" } | { mode: "edit"; user: User }>(null);
  const [error, setError] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  const load = () =>
    Promise.all([api.get<User[]>("/api/users"), api.get<{ groups: Group[] }>("/api/groups")])
      .then(([u, g]) => { setUsers(u); setGroups(g.groups); })
      .catch((e) => setError(errorText(e)));

  useEffect(() => { load(); }, []);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key === "/" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const groupName = useMemo(() => Object.fromEntries(groups.map((g) => [g.id, g])), [groups]);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (users ?? []).filter((u) => {
      if (filter === "student" && u.kind !== "student") return false;
      if (filter === "staff" && u.kind !== "staff") return false;
      if (filter === "pending" && (u.is_owner || (u.groups ?? []).length > 0)) return false;
      if (filter === "inactive" && u.active) return false;
      if (!needle) return true;
      return [u.username, u.email, u.github_login ?? "", fullName(u)].some((s) => s.toLowerCase().includes(needle));
    });
  }, [users, q, filter]);

  const counts = useMemo(() => {
    const u = users ?? [];
    return {
      all: u.length,
      student: u.filter((x) => x.kind === "student").length,
      staff: u.filter((x) => x.kind === "staff").length,
      pending: u.filter((x) => !x.is_owner && !(x.groups ?? []).length).length,
      inactive: u.filter((x) => !x.active).length,
    };
  }, [users]);

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Administration</div>
          <h1>Accounts</h1>
          <p>Every account is created here: there is no sign-up. An account sees nothing until it is added to a group.</p>
        </div>
        <button className="btn" onClick={() => setDrawer({ mode: "import" })}><Icon name="upload" /> Import CSV</button>
        <button className="btn btn-gold" onClick={() => setDrawer({ mode: "create" })}><Icon name="plus" /> New account</button>
      </div>

      {error && <Alert tone="ko">{error}</Alert>}

      <div className="card">
        <div className="toolbar">
          <div className="search">
            <Icon name="search" />
            <input ref={searchRef} className="input" placeholder="Search name, username, email, GitHub…  ( / )" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <div className="seg" role="group" aria-label="Filter">
            {(["all", "student", "staff", "pending", "inactive"] as Filter[]).map((f) => (
              <button key={f} aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {f === "all" ? "All" : f === "student" ? "Students" : f === "staff" ? "Staff" : f === "pending" ? "No group" : "Inactive"}
                <span className="mute" style={{ marginLeft: 6, fontSize: 11.5 }}>{counts[f]}</span>
              </button>
            ))}
          </div>
        </div>
        {!users ? (
          <div className="empty"><Spinner /></div>
        ) : shown.length === 0 ? (
          <Empty title={users.length <= 1 ? "No accounts yet" : "Nothing matches"}>
            {users.length <= 1 ? "Create accounts one by one or import a CSV file of a whole promotion." : "Try another search or filter."}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>Person</th><th>GitHub</th><th>Groups</th><th>Status</th><th>Last sign-in</th><th className="shrink" /></tr>
              </thead>
              <tbody>
                {shown.map((u) => (
                  <tr key={u.id} style={{ opacity: u.active ? 1 : 0.55 }}>
                    <td>
                      <div className="person">
                        <Avatar first={u.first_name} last={u.last_name} github={u.github_login} />
                        <div style={{ minWidth: 0 }}>
                          <b>{fullName(u)} {u.is_owner && <span className="badge badge-gold" style={{ marginLeft: 6 }}>Owner</span>}</b>
                          <span>{u.username}</span>
                        </div>
                      </div>
                    </td>
                    <td>{u.github_login ? <a href={`https://github.com/${u.github_login}`} target="_blank" rel="noreferrer" className="mono small">@{u.github_login}</a> : <span className="mute small">—</span>}</td>
                    <td>
                      <div className="chips">
                        {(u.groups ?? []).map((g) => groupName[g] && (
                          <span key={g} className={`badge ${groupName[g].kind === "staff" ? "badge-gold" : "badge-lapis"}`}>{groupName[g].slug}</span>
                        ))}
                        {!u.is_owner && !(u.groups ?? []).length && <span className="badge badge-warn badge-dot">no group</span>}
                      </div>
                    </td>
                    <td>
                      {!u.active ? <span className="badge badge-ko badge-dot">inactive</span>
                        : u.has_password ? <span className="badge badge-ok badge-dot">active</span>
                        : <span className="badge badge-dot">invited</span>}
                    </td>
                    <td className="mute small nowrap">{ago(u.last_login)}</td>
                    <td className="shrink">
                      <button className="btn btn-ghost btn-sm" onClick={() => setDrawer({ mode: "edit", user: u })}><Icon name="edit" /> Edit</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {drawer?.mode === "create" && <CreateUser groups={groups} onClose={() => setDrawer(null)} onDone={load} />}
      {drawer?.mode === "import" && <ImportUsers groups={groups} onClose={() => setDrawer(null)} onDone={load} />}
      {drawer?.mode === "edit" && <EditUser user={drawer.user} groups={groups} onClose={() => setDrawer(null)} onDone={load} />}
    </div>
  );
}

/* ---------- shared bits ---------- */

function KindSwitch({ kind, onChange }: { kind: Kind; onChange: (k: Kind) => void }) {
  return (
    <div className="seg" role="group" aria-label="Account type">
      <button type="button" aria-pressed={kind === "student"} onClick={() => onChange("student")}>Student</button>
      <button type="button" aria-pressed={kind === "staff"} onClick={() => onChange("staff")}>Staff</button>
    </div>
  );
}

function GroupPicker({ groups, kind, value, onChange }: { groups: Group[]; kind: Kind; value: number[]; onChange: (v: number[]) => void }) {
  const usable = groups.filter((g) => g.kind === (kind === "staff" ? "staff" : "students"));
  if (!usable.length) return <p className="mute small">No {kind === "staff" ? "staff" : "student"} group yet. The account will wait in "no group".</p>;
  return (
    <div className="chips">
      {usable.map((g) => (
        <button key={g.id} type="button" className="chip-toggle" aria-pressed={value.includes(g.id)}
          onClick={() => onChange(value.includes(g.id) ? value.filter((x) => x !== g.id) : [...value, g.id])}>
          {g.slug}
        </button>
      ))}
    </div>
  );
}

function InviteOutcome({ results }: { results: InviteResult[] }) {
  const manual = results.filter((r) => !r.mailed && r.link);
  if (!results.length) return null;
  return (
    <div className="stack">
      <Alert tone="gold" icon={manual.length ? "key" : "mail"}>
        {manual.length
          ? "Emails are not configured: share each activation link yourself (valid 72 hours)."
          : `${results.length} invitation email${results.length > 1 ? "s" : ""} sent.`}
      </Alert>
      {manual.map((r) => (
        <div key={r.username} className="stack-s">
          <span className="mono small">{r.username}</span>
          <CopyLink value={r.link!} />
        </div>
      ))}
    </div>
  );
}

/* ---------- create ---------- */

function CreateUser({ groups, onClose, onDone }: { groups: Group[]; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [kind, setKind] = useState<Kind>("student");
  const [f, setF] = useState({ first_name: "", last_name: "", email: "", github_login: "", username: "" });
  const [suggested, setSuggested] = useState("");
  const [sel, setSel] = useState<number[]>([]);
  const [invite, setInvite] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<InviteResult | null>(null);

  useEffect(() => {
    if (!f.first_name.trim() || !f.last_name.trim()) { setSuggested(""); return; }
    const t = setTimeout(() => {
      api.get<{ username: string }>(`/api/users/suggest-username?first_name=${encodeURIComponent(f.first_name)}&last_name=${encodeURIComponent(f.last_name)}`)
        .then((r) => setSuggested(r.username), () => undefined);
    }, 250);
    return () => clearTimeout(t);
  }, [f.first_name, f.last_name]);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api.post<InviteResult>("/api/users", { ...f, kind, groups: sel, send_invite: invite });
      toast(`Account ${r.username} created`, "ok");
      onDone();
      if (r.link) setResult(r);
      else onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    return (
      <Drawer title="Account created" subtitle={result.username} onClose={onClose}
        footer={<button className="btn btn-gold" onClick={onClose}>Done</button>}>
        <InviteOutcome results={[result]} />
      </Drawer>
    );
  }

  return (
    <Drawer title="New account" subtitle="The person receives a link to choose their password." onClose={onClose}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-gold" form="create-user" disabled={busy}>{busy && <span className="spinner" />} Create account</button>
      </>}>
      <form id="create-user" className="stack" onSubmit={submit}>
        {error && <Alert tone="ko">{error}</Alert>}
        <div className="field"><span>Type</span><KindSwitch kind={kind} onChange={(k) => { setKind(k); setSel([]); }} /></div>
        <div className="grid-2">
          <label className="field"><span>First name</span><input className="input" required autoFocus value={f.first_name} onChange={set("first_name")} /></label>
          <label className="field"><span>Last name</span><input className="input" required value={f.last_name} onChange={set("last_name")} /></label>
        </div>
        <label className="field">
          <span>Username</span>
          <input className="input input-mono" value={f.username} onChange={set("username")} placeholder={suggested || "firstname.lastname"} />
          <small>Leave empty to use <code>{suggested || "firstname.lastname"}</code> (accents removed).</small>
        </label>
        <label className="field"><span>Email</span><input className="input" type="email" required value={f.email} onChange={set("email")} /></label>
        <label className="field">
          <span>GitHub username</span>
          <input className="input input-mono" value={f.github_login} onChange={set("github_login")} placeholder="octocat" />
          <small>Used to create their repositories and to sign in with GitHub.</small>
        </label>
        <div className="field"><span>Groups</span><GroupPicker groups={groups} kind={kind} value={sel} onChange={setSel} /></div>
        <label className="check"><input type="checkbox" checked={invite} onChange={(e) => setInvite(e.target.checked)} /> Send the invitation email</label>
      </form>
    </Drawer>
  );
}

/* ---------- import ---------- */

interface ImportRow { line: number; first_name: string; last_name: string; email: string; username?: string; github_login?: string | null; status: "ok" | "error"; error?: string }

function ImportUsers({ groups, onClose, onDone }: { groups: Group[]; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [kind, setKind] = useState<Kind>("student");
  const [sel, setSel] = useState<number[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [over, setOver] = useState(false);
  const [rows, setRows] = useState<ImportRow[] | null>(null);
  const [invite, setInvite] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<InviteResult[] | null>(null);
  const input = useRef<HTMLInputElement>(null);

  async function send(dryRun: boolean) {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("kind", kind);
    fd.append("groups", sel.join(","));
    fd.append("dry_run", String(dryRun));
    fd.append("send_invites", String(invite));
    setBusy(true);
    setError("");
    try {
      const r = await api.post<{ rows: ImportRow[]; created: InviteResult[] }>("/api/users/import", fd);
      setRows(r.rows);
      if (!dryRun) {
        setCreated(r.created);
        toast(`${r.created.length} account${r.created.length === 1 ? "" : "s"} created`, "ok");
        onDone();
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => { setRows(null); if (file) send(true); /* eslint-disable-line */ }, [file, kind, sel.join(",")]);

  const ok = rows?.filter((r) => r.status === "ok").length ?? 0;
  const bad = (rows?.length ?? 0) - ok;

  if (created) {
    return (
      <Drawer title="Import complete" subtitle={`${created.length} accounts created`} onClose={onClose}
        footer={<button className="btn btn-gold" onClick={onClose}>Done</button>}>
        <InviteOutcome results={created} />
      </Drawer>
    );
  }

  return (
    <Drawer title="Import accounts" subtitle="Preview first: nothing is created until you confirm." onClose={onClose}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-gold" disabled={!ok || busy} onClick={() => send(false)}>
          {busy && <span className="spinner" />} Create {ok || ""} account{ok === 1 ? "" : "s"}
        </button>
      </>}>
      <div className="stack">
        {error && <Alert tone="ko">{error}</Alert>}
        <div className="field"><span>Type of every account</span><KindSwitch kind={kind} onChange={(k) => { setKind(k); setSel([]); }} /></div>
        <div className="field"><span>Add everyone to</span><GroupPicker groups={groups} kind={kind} value={sel} onChange={setSel} /></div>
        <div
          className={`dropzone ${over ? "over" : ""}`} role="button" tabIndex={0}
          onClick={() => input.current?.click()} onKeyDown={(e) => e.key === "Enter" && input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]); }}
        >
          <Icon name="upload" />
          <b style={{ color: "var(--ink)" }}>{file ? file.name : "Drop a CSV file or click to choose"}</b>
          <span className="small">Header: <code>first_name, last_name, email, github</code> — optional <code>username</code>, <code>groups</code>. Comma or semicolon.</span>
          <input ref={input} type="file" accept=".csv,text/csv,text/plain" hidden onChange={(e) => e.target.files?.[0] && setFile(e.target.files[0])} />
        </div>
        <label className="check"><input type="checkbox" checked={invite} onChange={(e) => setInvite(e.target.checked)} /> Send invitation emails</label>
        {busy && !rows && <div className="row"><Spinner /> <span className="mute">Reading the file…</span></div>}
        {rows && (
          <div className="card" style={{ overflow: "hidden" }}>
            <div className="card-head">
              <h3>Preview</h3><div className="grow" />
              <span className="badge badge-ok">{ok} ready</span>
              {bad > 0 && <span className="badge badge-ko">{bad} rejected</span>}
            </div>
            <div className="table-wrap" style={{ maxHeight: 360 }}>
              <table className="table">
                <thead><tr><th>#</th><th>Person</th><th>Result</th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.line}>
                      <td className="mute small mono">{r.line}</td>
                      <td>
                        <b style={{ fontWeight: 600 }}>{r.first_name} {r.last_name}</b>
                        <div className="mute small">{r.email}</div>
                      </td>
                      <td>
                        {r.status === "ok"
                          ? <span className="mono small" style={{ color: "var(--ok)" }}>{r.username}{r.github_login ? ` · @${r.github_login}` : ""}</span>
                          : <span className="small" style={{ color: "var(--ko)" }}>{r.error}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </Drawer>
  );
}

/* ---------- edit ---------- */

function EditUser({ user, groups, onClose, onDone }: { user: User; groups: Group[]; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const { me } = useAuth();
  const [f, setF] = useState({
    first_name: user.first_name, last_name: user.last_name, email: user.email,
    github_login: user.github_login ?? "", username: user.username,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [link, setLink] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<null | "delete" | "toggle">(null);
  const self = me?.user.id === user.id;
  const locked = user.is_owner && !me?.user.is_owner;
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const mine = groups.filter((g) => (user.groups ?? []).includes(g.id));

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.patch(`/api/users/${user.id}`, f);
      toast("Account updated", "ok");
      onDone();
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function reinvite() {
    try {
      const r = await api.post<{ mailed: boolean; link: string | null }>(`/api/users/${user.id}/invite`);
      if (r.link) setLink(r.link);
      else toast("A new link was emailed", "ok");
    } catch (err) {
      toast(errorText(err), "ko");
    }
  }

  return (
    <Drawer
      title={fullName(user)} subtitle={<span className="mono">{user.username}</span>} onClose={onClose}
      footer={locked ? <button className="btn" onClick={onClose}>Close</button> : <>
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-gold" form="edit-user" disabled={busy}>{busy && <span className="spinner" />} Save</button>
      </>}
    >
      {locked ? (
        <Alert tone="gold" icon="lock">This is the owner account. Only the owner can change it.</Alert>
      ) : (
        <form id="edit-user" className="stack" onSubmit={save}>
          {error && <Alert tone="ko">{error}</Alert>}
          <div className="grid-2">
            <label className="field"><span>First name</span><input className="input" required value={f.first_name} onChange={set("first_name")} /></label>
            <label className="field"><span>Last name</span><input className="input" required value={f.last_name} onChange={set("last_name")} /></label>
          </div>
          <label className="field"><span>Username</span><input className="input input-mono" required value={f.username} onChange={set("username")} /></label>
          <label className="field"><span>Email</span><input className="input" type="email" required value={f.email} onChange={set("email")} /></label>
          <label className="field"><span>GitHub username</span><input className="input input-mono" value={f.github_login} onChange={set("github_login")} /></label>
          <div className="field">
            <span>Groups</span>
            <div className="chips">
              {mine.length ? mine.map((g) => <span key={g.id} className={`badge ${g.kind === "staff" ? "badge-gold" : "badge-lapis"}`}>{g.slug}</span>)
                : <span className="mute small">No group: this account only sees a waiting screen.</span>}
            </div>
            <small>Manage memberships from the Groups page.</small>
          </div>

          <hr style={{ margin: "8px 0" }} />
          <div className="stack-s">
            <span className="label">Access</span>
            <div className="row row-wrap">
              <button type="button" className="btn btn-sm" onClick={reinvite}><Icon name="key" /> {user.has_password ? "Send a password reset link" : "New activation link"}</button>
              {!user.is_owner && !self && (
                <button type="button" className="btn btn-sm" onClick={() => setConfirm("toggle")}>
                  <Icon name={user.active ? "ban" : "check"} /> {user.active ? "Deactivate" : "Reactivate"}
                </button>
              )}
              {!user.is_owner && !self && (
                <button type="button" className="btn btn-sm btn-danger" onClick={() => setConfirm("delete")}><Icon name="trash" /> Delete</button>
              )}
            </div>
            {link && <CopyLink value={link} />}
          </div>
        </form>
      )}

      {confirm === "toggle" && (
        <Confirm
          title={user.active ? "Deactivate this account?" : "Reactivate this account?"}
          body={user.active ? `${fullName(user)} is signed out everywhere and cannot sign in anymore. Their work is kept.` : `${fullName(user)} can sign in again.`}
          action={user.active ? "Deactivate" : "Reactivate"} danger={user.active}
          onClose={() => setConfirm(null)}
          onConfirm={async () => {
            await api.patch(`/api/users/${user.id}`, { active: !user.active }).then(
              () => { toast(user.active ? "Account deactivated" : "Account reactivated", "ok"); onDone(); onClose(); },
              (e) => toast(errorText(e), "ko"),
            );
          }}
        />
      )}
      {confirm === "delete" && (
        <Confirm
          title="Delete this account?" danger action="Delete forever"
          body={<>This removes <b>{fullName(user)}</b> and their memberships. It cannot be undone. Deactivating keeps their history.</>}
          onClose={() => setConfirm(null)}
          onConfirm={async () => {
            await api.del(`/api/users/${user.id}`).then(
              () => { toast("Account deleted", "ok"); onDone(); onClose(); },
              (e) => toast(errorText(e), "ko"),
            );
          }}
        />
      )}
    </Drawer>
  );
}
