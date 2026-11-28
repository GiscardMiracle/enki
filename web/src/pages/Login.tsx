import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Icon } from "../components/Icon";
import { Alert } from "../components/ui";
import { api, errorText } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { Me } from "../lib/types";
import AuthLayout from "./AuthLayout";

export default function Login() {
  const { setMe } = useAuth();
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [params, setParams] = useSearchParams();
  const [error, setError] = useState(params.get("error") ?? "");
  const [github, setGithub] = useState(false);

  useEffect(() => {
    api.get<{ github: boolean }>("/api/auth/config").then((c) => setGithub(c.github), () => undefined);
    if (params.has("error")) setParams({}, { replace: true });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setMe(await api.post<Me>("/api/auth/login", { login, password }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <div>
        <div className="eyebrow">Welcome back</div>
        <h2 style={{ marginTop: 12 }}>Enter the archive</h2>
        <p className="lead">Sign in to reach your assignments, defenses and results.</p>
      </div>
      <form className="stack" onSubmit={submit}>
        {error && <Alert tone="ko">{error}</Alert>}
        {github && (
          <>
            <a className="btn btn-lg btn-block" href="/api/auth/github/start"><Icon name="github" /> Sign in with GitHub</a>
            <div className="divider-star small" style={{ color: "var(--mute)" }}>or</div>
          </>
        )}
        <label className="field">
          <span>Username or email</span>
          <input className="input" autoComplete="username" autoFocus required value={login}
            onChange={(e) => setLogin(e.target.value)} placeholder="firstname.lastname" />
        </label>
        <label className="field">
          <span className="row" style={{ justifyContent: "space-between" }}>
            Password <Link to="/forgot" style={{ letterSpacing: 0, textTransform: "none", fontWeight: 500 }}>Forgot?</Link>
          </span>
          <div style={{ position: "relative" }}>
            <input className="input" type={show ? "text" : "password"} autoComplete="current-password" required
              value={password} onChange={(e) => setPassword(e.target.value)} style={{ paddingRight: 44 }} />
            <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => setShow(!show)}
              aria-label={show ? "Hide password" : "Show password"} style={{ position: "absolute", right: 6, top: 6 }}>
              <Icon name={show ? "ban" : "eye"} />
            </button>
          </div>
        </label>
        <button className="btn btn-gold btn-lg btn-block" disabled={busy} style={{ marginTop: 6 }}>
          {busy ? <span className="spinner" /> : null} Sign in <Icon name="arrowRight" />
        </button>
      </form>
      <p className="mute small" style={{ textAlign: "center" }}>
        No sign-up here: your account is created by the ENKI team.
      </p>
    </AuthLayout>
  );
}
