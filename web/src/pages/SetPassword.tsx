import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Icon } from "../components/Icon";
import { Alert, Spinner } from "../components/ui";
import { api, errorText } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { Me } from "../lib/types";
import AuthLayout from "./AuthLayout";

const MIN = 10;

function strength(p: string): number {
  let s = 0;
  if (p.length >= MIN) s++;
  if (p.length >= 14) s++;
  if (/[a-z]/.test(p) && /[A-Z]/.test(p)) s++;
  if (/\d/.test(p) && /[^A-Za-z0-9]/.test(p)) s++;
  return s;
}

export default function SetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const { setMe } = useAuth();
  const nav = useNavigate();
  const [info, setInfo] = useState<{ username: string; first_name: string; purpose: string } | null>(null);
  const [linkError, setLinkError] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) { setLinkError("This link is incomplete."); return; }
    api.post<typeof info>("/api/auth/link", { token }).then(setInfo, (e) => setLinkError(errorText(e)));
  }, [token]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (password !== confirm) { setError("The two passwords differ."); return; }
    setBusy(true);
    setError("");
    try {
      setMe(await api.post<Me>("/api/auth/set-password", { token, password }));
      nav("/", { replace: true });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const s = strength(password);
  return (
    <AuthLayout>
      {linkError ? (
        <>
          <div>
            <div className="eyebrow">Link expired</div>
            <h2 style={{ marginTop: 12 }}>This tablet has crumbled</h2>
          </div>
          <Alert tone="ko">{linkError}</Alert>
          <Link to="/forgot" className="btn btn-block">Request a new link</Link>
        </>
      ) : !info ? (
        <div className="row" style={{ justifyContent: "center" }}><Spinner /></div>
      ) : (
        <>
          <div>
            <div className="eyebrow">{info.purpose === "invite" ? "Activate your account" : "New password"}</div>
            <h2 style={{ marginTop: 12 }}>{info.purpose === "invite" ? `Welcome, ${info.first_name}` : "Choose a new password"}</h2>
            <p className="lead">Your username is <code className="gold-text" style={{ fontWeight: 600 }}>{info.username}</code>.</p>
          </div>
          <form className="stack" onSubmit={submit}>
            {error && <Alert tone="ko">{error}</Alert>}
            <label className="field">
              <span>Password</span>
              <input className="input" type="password" autoComplete="new-password" autoFocus required minLength={MIN}
                value={password} onChange={(e) => setPassword(e.target.value)} />
              <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 4 }} aria-hidden="true">
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} style={{ height: 3, borderRadius: 3, background: i < s ? "var(--gold-grad)" : "var(--line-strong)", transition: ".3s" }} />
                ))}
              </div>
              <small>At least {MIN} characters. A passphrase works well.</small>
            </label>
            <label className="field">
              <span>Confirm</span>
              <input className="input" type="password" autoComplete="new-password" required value={confirm}
                onChange={(e) => setConfirm(e.target.value)} />
            </label>
            <button className="btn btn-gold btn-lg btn-block" disabled={busy}>
              {busy && <span className="spinner" />} Save and sign in <Icon name="arrowRight" />
            </button>
          </form>
        </>
      )}
    </AuthLayout>
  );
}
