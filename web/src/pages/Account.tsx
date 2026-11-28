import { useState, type FormEvent } from "react";
import { Alert, Avatar, useToast } from "../components/ui";
import { api, errorText } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fullName } from "../lib/format";

export default function Account() {
  const { me } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ current: "", password: "", confirm: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!me) return null;
  const u = me.user;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (f.password !== f.confirm) { setError("The two passwords differ."); return; }
    setBusy(true);
    setError("");
    try {
      await api.post("/api/auth/password", { current: f.current, password: f.password });
      toast("Password changed. Your other sessions were signed out.", "ok");
      setF({ current: "", password: "", confirm: "" });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const rows: [string, string][] = [
    ["Username", u.username], ["Email", u.email], ["GitHub", u.github_login ? `@${u.github_login}` : "not linked"],
  ];

  return (
    <div className="page" style={{ maxWidth: 860 }}>
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">My account</div>
          <h1>{fullName(u)}</h1>
        </div>
      </div>
      <div className="stack" style={{ gap: 24 }}>
        <div className="card card-pad framed row" style={{ gap: 20, alignItems: "center", flexWrap: "wrap" }}>
          <Avatar first={u.first_name} last={u.last_name} github={u.github_login} size={72} />
          <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "auto 1fr", gap: "6px 20px" }}>
            {rows.map(([k, v]) => (
              <div key={k} style={{ display: "contents" }}>
                <dt className="label" style={{ alignSelf: "center" }}>{k}</dt>
                <dd className="mono" style={{ margin: 0 }}>{v}</dd>
              </div>
            ))}
          </dl>
        </div>
        <p className="mute small">Your name, email and GitHub username are managed by the ENKI team. Ask them for a change.</p>
        <form className="card card-pad stack" onSubmit={submit}>
          <h3 style={{ fontSize: 17 }}>{u.has_password ? "Change password" : "Set a password"}</h3>
          {error && <Alert tone="ko">{error}</Alert>}
          {u.has_password && (
            <label className="field"><span>Current password</span>
              <input className="input" type="password" autoComplete="current-password" required value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} /></label>
          )}
          <div className="grid-2">
            <label className="field"><span>New password</span>
              <input className="input" type="password" autoComplete="new-password" required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></label>
            <label className="field"><span>Confirm</span>
              <input className="input" type="password" autoComplete="new-password" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></label>
          </div>
          <div><button className="btn btn-gold" disabled={busy}>{busy && <span className="spinner" />} Save password</button></div>
        </form>
      </div>
    </div>
  );
}
