import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Icon } from "../components/Icon";
import { Alert } from "../components/ui";
import { api, errorText } from "../lib/api";
import AuthLayout from "./AuthLayout";

export default function Forgot() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState<null | { mail: boolean }>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setDone(await api.post<{ mail: boolean }>("/api/auth/forgot", { email }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <div>
        <div className="eyebrow">Password recovery</div>
        <h2 style={{ marginTop: 12 }}>Forgot your password?</h2>
        <p className="lead">Enter the email of your account and we will send you a link.</p>
      </div>
      {done ? (
        <Alert tone="gold" icon="mail">
          {done.mail
            ? "If an account uses this address, a link is on its way. It is valid for 2 hours."
            : "Emails are not enabled on this server yet: ask an administrator for a new link."}
        </Alert>
      ) : (
        <form className="stack" onSubmit={submit}>
          {error && <Alert tone="ko">{error}</Alert>}
          <label className="field">
            <span>Email</span>
            <input className="input" type="email" autoComplete="email" autoFocus required value={email}
              onChange={(e) => setEmail(e.target.value)} />
          </label>
          <button className="btn btn-gold btn-lg btn-block" disabled={busy}>
            {busy && <span className="spinner" />} Send the link
          </button>
        </form>
      )}
      <Link to="/" className="btn btn-ghost"><Icon name="arrowLeft" /> Back to sign in</Link>
    </AuthLayout>
  );
}
