import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Icon, type IconName } from "./Icon";

/** Dashboard card: icon, title, optional "See all" link, then rows (.dash-row). */
export function Panel({ icon, title, to, urgent, children }: { icon: IconName; title: string; to?: string; urgent?: boolean; children: ReactNode }) {
  return (
    <section className={`card panel ${urgent ? "dash-urgent" : ""}`}>
      <header className="panel-head">
        <span className="panel-icon"><Icon name={icon} size={15} /></span>
        <h3>{title}</h3>
        <div className="grow" />
        {to && <Link to={to} className="small">See all <Icon name="chevronRight" size={12} /></Link>}
      </header>
      <div className="panel-body">{children}</div>
    </section>
  );
}

export const Quiet = ({ children }: { children: ReactNode }) => <p className="mute small panel-quiet">{children}</p>;

/** Stat tile; a link when `to` is given. */
export function Stat({ icon, label, value, hint, to }: { icon: IconName; label: string; value: ReactNode; hint: ReactNode; to?: string }) {
  const body = (
    <>
      <div className="ring" />
      <div className="label"><Icon name={icon} /> {label}</div>
      <div className="value">{value ?? <span className="skeleton" style={{ display: "inline-block", width: 48, height: 34 }} />}</div>
      <div className="hint">{hint}</div>
    </>
  );
  return to ? <Link to={to} className="card stat stat-link">{body}</Link> : <div className="card stat">{body}</div>;
}
