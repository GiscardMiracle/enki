import { Icon } from "../components/Icon";
import { GlyphRain, Tablet } from "../components/Ornaments";
import { useAuth } from "../lib/auth";

/** Signed in, but in no group yet: nothing else is reachable. */
export default function Pending() {
  const { me, logout, refresh } = useAuth();
  if (!me) return null;
  return (
    <div className="pending">
      <GlyphRain columns={10} />
      <div className="card framed pending-card">
        <Tablet className="tablet" />
        <div className="eyebrow">Account ready</div>
        <h1>Your tablet is not yet inscribed</h1>
        <p className="mute" style={{ maxWidth: 420 }}>
          Welcome, {me.user.first_name}. Your account exists, but you have not been added to a group yet.
          Your assignments, defenses and results will appear here as soon as you are.
        </p>
        <div className="row row-wrap" style={{ justifyContent: "center", marginTop: 8 }}>
          <button className="btn btn-gold" onClick={() => refresh()}><Icon name="refresh" /> Check again</button>
          <button className="btn btn-ghost" onClick={logout}><Icon name="logout" /> Sign out</button>
        </div>
        <p className="mute small mono">{me.user.username}</p>
      </div>
    </div>
  );
}
