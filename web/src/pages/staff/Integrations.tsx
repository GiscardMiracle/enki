import { useEffect, useState } from "react";
import { Icon } from "../../components/Icon";
import { Alert, CopyLink, Spinner } from "../../components/ui";
import { api, errorText } from "../../lib/api";

interface Status {
  org: string; prefix: string; app_configured: boolean; oauth_configured: boolean; mail_configured: boolean;
  callback_url: string; homepage_url: string;
  permissions: { repository: Record<string, string>; organization: Record<string, string> };
  status: null | {
    org: string; name: string; avatar: string | null; plan: string | null; installation_id: number;
    base_permission: string | null; members_can_create_repositories: boolean | null;
  };
  error: string | null;
}

/** ok: true = good, false = to fix, null = ENKI cannot tell. */
function Check({ ok, label, hint }: { ok: boolean | null; label: string; hint?: string }) {
  return (
    <div className="row" style={{ alignItems: "flex-start" }}>
      <span className={`badge ${ok === null ? "" : ok ? "badge-ok" : "badge-warn"}`} style={{ width: 22, padding: 0, justifyContent: "center" }}>
        <Icon name={ok === null ? "info" : ok ? "check" : "alert"} size={12} />
      </span>
      <div><b style={{ fontWeight: 600 }}>{label}</b>{hint && <div className="mute small">{hint}</div>}</div>
    </div>
  );
}

export default function Integrations() {
  const [s, setS] = useState<Status | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const load = () => { setLoading(true); api.get<Status>("/api/integrations/github").then(setS, (e) => setError(errorText(e))).finally(() => setLoading(false)); };
  useEffect(load, []);

  if (error) return <div className="page"><Alert tone="ko">{error}</Alert></div>;
  if (!s) return <div className="page"><div className="empty"><Spinner /></div></div>;
  const connected = !!s.status;
  const base = s.status?.base_permission;

  return (
    <div className="page" style={{ maxWidth: 1020 }}>
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Administration</div>
          <h1>Integrations</h1>
          <p>ENKI acts on GitHub through its own GitHub App: no personal token, short-lived credentials, every action signed by the app.</p>
        </div>
        <button className="btn" onClick={load} disabled={loading}>{loading ? <Spinner /> : <Icon name="refresh" />} Check again</button>
      </div>

      <div className="stack" style={{ gap: 24 }}>
        <div className="card card-pad framed stack">
          <div className="row">
            {s.status?.avatar ? <img src={s.status.avatar} alt="" width={44} height={44} style={{ borderRadius: 10 }} /> : <span className="avatar"><Icon name="github" /></span>}
            <div className="grow">
              <h3 style={{ fontSize: 17 }}>GitHub · {s.org || "organization not set"}</h3>
              <p className="mute small">{connected ? `Connected · installation #${s.status!.installation_id} · plan ${s.status!.plan ?? "?"}` : "Not connected"}</p>
            </div>
            <span className={`badge badge-dot ${connected ? "badge-ok" : "badge-warn"}`}>{connected ? "connected" : "setup needed"}</span>
          </div>
          {s.error && <Alert tone="ko">{s.error}</Alert>}
          <div className="grid-2">
            <Check ok={!!s.org} label="Organization" hint="ENKI_GITHUB_ORG" />
            <Check ok={s.app_configured} label="App credentials" hint="ENKI_GITHUB_APP_ID, ENKI_GITHUB_APP_KEY_FILE" />
            <Check ok={connected} label="App installed on the organization" />
            <Check ok={s.oauth_configured} label="Sign in with GitHub" hint="ENKI_GITHUB_CLIENT_ID, ENKI_GITHUB_CLIENT_SECRET" />
            <Check
              ok={!connected || base == null ? null : base === "none" && s.status!.members_can_create_repositories === false}
              label="Base permission: No permission, no repository creation by members"
              hint={!connected ? "Checked once connected."
                : base == null ? "Cannot be checked: give the app Organization → Administration: Read-only to let ENKI verify it."
                : `Base permission "${base}"${s.status!.members_can_create_repositories ? ", members can create repositories" : ""}.`} />
            <Check ok={s.mail_configured} label="Emails (SMTP)" hint="Invitations and password resets" />
          </div>
        </div>

        <div className="card card-pad stack">
          <div><div className="eyebrow">Setup guide</div><h3 style={{ fontSize: 18, marginTop: 8 }}>Create the ENKI GitHub App</h3></div>
          <ol className="guide">
            <li>
              Open <a href={`https://github.com/organizations/${s.org || "<org>"}/settings/apps/new`} target="_blank" rel="noreferrer">
              Organization settings → Developer settings → GitHub Apps → New GitHub App</a>.
            </li>
            <li><div className="stack-s">
              <span>Name: <code>ENKI {s.org}</code> (must be unique on GitHub). Homepage URL:</span>
              <CopyLink value={s.homepage_url} />
            </div></li>
            <li><div className="stack-s">
              <span>Callback URL (for <i>Sign in with GitHub</i>):</span>
              <CopyLink value={s.callback_url} />
              <span className="mute small">Leave “Request user authorization during installation” unchecked. Uncheck “Webhook → Active”.</span>
            </div></li>
            <li><div className="stack-s">
              <span>Permissions — everything else stays on <i>No access</i>:</span>
              <table className="table" style={{ fontSize: 13 }}>
                <tbody>
                  {Object.entries(s.permissions.repository).map(([k, v]) => <tr key={k}><td className="nowrap"><span className="badge">Repository</span> <b>{k}</b></td><td className="mute">{v}</td></tr>)}
                  {Object.entries(s.permissions.organization).map(([k, v]) => <tr key={k}><td className="nowrap"><span className="badge badge-gold">Organization</span> <b>{k}</b></td><td className="mute">{v}</td></tr>)}
                </tbody>
              </table>
            </div></li>
            <li>“Where can this GitHub App be installed?” → <b>Only on this account</b>. Create the app.</li>
            <li>On the app page: note the <b>App ID</b> and the <b>Client ID</b>, generate a <b>client secret</b> and a <b>private key</b> (.pem).</li>
            <li>“Install App” → install it on <b>{s.org || "the organization"}</b>, <b>All repositories</b>.</li>
            <li><div className="stack-s">
              <span>On the server, copy the key and fill <code>/opt/enki/.env</code>, then restart ENKI:</span>
              <pre className="card" style={{ padding: 14, margin: 0, overflowX: "auto", fontSize: 12.5 }}>{`sudo install -o enki -g enki -m 600 enki.private-key.pem /opt/enki/data/github-app.pem

ENKI_GITHUB_ORG=${s.org || "<org>"}
ENKI_GITHUB_APP_ID=<App ID>
ENKI_GITHUB_APP_KEY_FILE=/opt/enki/data/github-app.pem
ENKI_GITHUB_CLIENT_ID=<Client ID>
ENKI_GITHUB_CLIENT_SECRET=<client secret>

sudo systemctl restart enki`}</pre>
            </div></li>
            <li>In the organization settings → <b>Member privileges</b>: base permission <b>No permission</b>, and turn off repository creation by members.</li>
          </ol>
        </div>
      </div>
    </div>
  );
}
