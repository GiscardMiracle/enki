import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { fullName } from "../lib/format";
import { useTheme, type ThemeChoice } from "../lib/theme";
import { Icon, type IconName } from "./Icon";
import { Circuit } from "./Ornaments";
import { Avatar, useScrolled } from "./ui";

interface Item { to: string; label: string; icon: IconName; permission?: string }

const STAFF: { title: string; items: Item[] }[] = [
  {
    title: "Workspace",
    items: [
      { to: "/", label: "Overview", icon: "home" },
      { to: "/assignments", label: "Assignments", icon: "scroll" },
      { to: "/exams", label: "Live exams", icon: "hourglass" },
    ],
  },
  {
    title: "Administration",
    items: [
      { to: "/users", label: "Accounts", icon: "users", permission: "users.manage" },
      { to: "/groups", label: "Groups", icon: "groups" },
      { to: "/integrations", label: "Integrations", icon: "github", permission: "integrations.manage" },
    ],
  },
];

const STUDENT: { title: string; items: Item[] }[] = [
  { title: "Workspace", items: [{ to: "/", label: "Home", icon: "home" }] },
];

const ROLE_LABEL = { owner: "Owner", staff: "Staff", student: "Student", pending: "Pending" } as const;

function ThemeSwitch() {
  const [theme, setTheme] = useTheme();
  const opts: [ThemeChoice, IconName, string][] = [["light", "sun", "Light"], ["system", "monitor", "System"], ["dark", "moon", "Dark"]];
  return (
    <div className="seg" role="group" aria-label="Theme" style={{ width: "100%" }}>
      {opts.map(([v, icon, label]) => (
        <button key={v} aria-pressed={theme === v} onClick={() => setTheme(v)} title={label} style={{ flex: 1, display: "grid", placeItems: "center" }}>
          <Icon name={icon} size={15} />
        </button>
      ))}
    </div>
  );
}

export function Brand() {
  return (
    <div className="brand">
      <div className="brand-medal"><img src="/medallion.webp" alt="" /></div>
      <div>
        <div className="brand-name gold-text">ENKI</div>
        <div className="brand-sub">Where knowledge becomes skill</div>
      </div>
    </div>
  );
}

export default function Shell() {
  const { me, can, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  const scrolled = useScrolled();
  useEffect(() => setOpen(false), [loc.pathname]);
  if (!me) return null;
  const sections = me.role === "student" ? STUDENT : STAFF;

  return (
    <div className={`shell ${open ? "nav-open" : ""}`}>
      <div className="scrim" onClick={() => setOpen(false)} />
      <aside className="sidebar">
        <Circuit className="circuit" />
        <Brand />
        <nav className="nav" aria-label="Main">
          {sections.map((s) => {
            const items = s.items.filter((i) => !i.permission || can(i.permission));
            if (!items.length) return null;
            return (
              <div key={s.title}>
                <div className="nav-title">{s.title}</div>
                {items.map((i) => (
                  <NavLink key={i.to} to={i.to} end={i.to === "/"}>
                    <Icon name={i.icon} /> {i.label}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>
        <div className="sidebar-foot">
          <ThemeSwitch />
          <div className="me-card">
            <NavLink to="/account" className="row grow" style={{ color: "inherit", gap: 10 }} title="My account">
              <Avatar first={me.user.first_name} last={me.user.last_name} github={me.user.github_login} />
              <div className="grow">
                <b>{fullName(me.user)}</b>
                <span>{ROLE_LABEL[me.role]}</span>
              </div>
            </NavLink>
            <button className="btn btn-ghost btn-icon btn-sm" title="Sign out" aria-label="Sign out" onClick={logout}>
              <Icon name="logout" />
            </button>
          </div>
        </div>
      </aside>
      <div className="main">
        <header className={`topbar ${scrolled ? "scrolled" : ""}`}>
          <button className="btn btn-ghost btn-icon menu-btn" onClick={() => setOpen(true)} aria-label="Open menu"><Icon name="menu" /></button>
          <div className="crumbs"><span className="display" style={{ letterSpacing: ".3em", fontSize: 12 }}>ENKI</span></div>
          <div className="grow" />
          <span className="badge badge-gold">{ROLE_LABEL[me.role]}</span>
        </header>
        <Outlet />
      </div>
    </div>
  );
}
