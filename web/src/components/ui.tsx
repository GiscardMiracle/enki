import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { initials } from "../lib/format";
import { Icon, type IconName } from "./Icon";
import { Tablet } from "./Ornaments";

/* ---------- toasts ---------- */

type Tone = "ok" | "ko" | "info";
interface ToastItem { id: number; tone: Tone; text: string }
const ToastCtx = createContext<(text: string, tone?: Tone) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((text: string, tone: Tone = "info") => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs, { id, tone, text }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), tone === "ko" ? 7000 : 4200);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      {createPortal(
        <div className="toasts" role="status" aria-live="polite">
          {items.map((t) => <div key={t.id} className={`toast ${t.tone}`}>{t.text}</div>)}
        </div>,
        document.body,
      )}
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);

/* ---------- overlays ---------- */

function useEscape(onClose: () => void) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
}

export function Drawer({ title, subtitle, onClose, children, footer }: {
  title: ReactNode; subtitle?: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode;
}) {
  useEscape(onClose);
  return createPortal(
    <>
      <div className="overlay" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true">
        <header className="drawer-head">
          <div className="grow">
            <div className="eyebrow">ENKI</div>
            <h2 style={{ marginTop: 6 }}>{title}</h2>
            {subtitle && <p>{subtitle}</p>}
          </div>
          <button className="btn btn-ghost btn-icon btn-sm" onClick={onClose} aria-label="Close"><Icon name="close" /></button>
        </header>
        <div className="drawer-body">{children}</div>
        {footer && <footer className="drawer-foot">{footer}</footer>}
      </aside>
    </>,
    document.body,
  );
}

export function Modal({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  useEscape(onClose);
  return createPortal(
    <>
      <div className="overlay" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true">{children}</div>
    </>,
    document.body,
  );
}

export function Confirm({ title, body, action, danger, disabled, onConfirm, onClose }: {
  title: string; body: ReactNode; action: string; danger?: boolean; disabled?: boolean; onConfirm: () => Promise<void> | void; onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal onClose={onClose}>
      <div className="stack">
        <h3 style={{ fontSize: 18 }}>{title}</h3>
        <div className="mute">{body}</div>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 8 }}>
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button
            className={`btn ${danger ? "btn-danger" : "btn-gold"}`} disabled={busy || disabled}
            onClick={async () => { setBusy(true); try { await onConfirm(); onClose(); } finally { setBusy(false); } }}
          >
            {busy && <span className="spinner" />}{action}
          </button>
        </div>
      </div>
    </Modal>
  );
}

/* ---------- small pieces ---------- */

export function Avatar({ first, last, github, size = 34 }: { first: string; last: string; github?: string | null; size?: number }) {
  const [failed, setFailed] = useState(false);
  return (
    <span className="avatar" style={{ ["--s" as string]: `${size}px` }}>
      {github && !failed
        ? <img src={`https://github.com/${encodeURIComponent(github)}.png?size=${size * 2}`} alt="" loading="lazy" onError={() => setFailed(true)} />
        : initials(first, last)}
    </span>
  );
}

export function CopyLink({ value }: { value: string }) {
  const toast = useToast();
  return (
    <div className="copy-box">
      <code title={value}>{value}</code>
      <button
        type="button" className="btn btn-sm"
        onClick={() => navigator.clipboard.writeText(value).then(() => toast("Link copied", "ok"), () => toast("Copy failed", "ko"))}
      >
        <Icon name="copy" /> Copy
      </button>
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <Tablet className="glyph" />
      <h3>{title}</h3>
      {children && <p style={{ maxWidth: 420 }}>{children}</p>}
      {action && <div style={{ marginTop: 8 }}>{action}</div>}
    </div>
  );
}

export function Alert({ tone = "info", icon, children }: { tone?: "ko" | "info" | "gold"; icon?: IconName; children: ReactNode }) {
  return (
    <div className={`alert alert-${tone}`} role={tone === "ko" ? "alert" : undefined}>
      <Icon name={icon ?? (tone === "ko" ? "alert" : "info")} />
      <div>{children}</div>
    </div>
  );
}

export function Spinner() {
  return <span className="spinner" aria-label="Loading" />;
}

/** Tracks whether the page has scrolled (to draw the top bar's bottom border). */
export function useScrolled() {
  const [scrolled, setScrolled] = useState(false);
  const raf = useRef(0);
  useEffect(() => {
    const h = () => {
      cancelAnimationFrame(raf.current);
      raf.current = requestAnimationFrame(() => setScrolled(window.scrollY > 4));
    };
    window.addEventListener("scroll", h, { passive: true });
    return () => window.removeEventListener("scroll", h);
  }, []);
  return scrolled;
}

/* ---------- date and time ---------- */

const pad2 = (n: number) => String(n).padStart(2, "0");

/** Two-digit field (hours or minutes): free typing, arrows to step, padded and clamped on blur. */
function TwoDigits({ value, max, label, disabled, onChange }: {
  value: string; max: number; label: string; disabled?: boolean; onChange: (v: string) => void;
}) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const commit = (raw: string) => {
    const n = Math.min(max, Math.max(0, Number(raw) || 0));
    setText(pad2(n));
    if (pad2(n) !== value) onChange(pad2(n));
  };
  return (
    <input className="input datetime-num" aria-label={label} inputMode="numeric" maxLength={2} disabled={disabled} value={text}
      onFocus={(e) => e.currentTarget.select()}
      onChange={(e) => {
        const t = e.target.value.replace(/\D/g, "").slice(0, 2);
        setText(t);
        if (t.length === 2 && Number(t) <= max) onChange(t);
      }}
      onBlur={() => commit(text)}
      onKeyDown={(e) => {
        if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
        e.preventDefault();
        const n = ((Number(text) || 0) + (e.key === "ArrowUp" ? 1 : -1) + max + 1) % (max + 1);
        setText(pad2(n)); onChange(pad2(n));
      }} />
  );
}

/**
 * Same value as <input type="datetime-local"> ("YYYY-MM-DDTHH:MM", local time) but split in a date picker and
 * a 24-hour time typed freely: the native combined picker overflows narrow drawers and hides minutes and AM/PM.
 */
export function DateTimeInput({ value, onChange, required, defaultTime = "23:59", clearable }: {
  value: string; onChange: (v: string) => void; required?: boolean; defaultTime?: string; clearable?: boolean;
}) {
  const [date, time = defaultTime] = value ? value.split("T") : ["", defaultTime];
  const [hh, mm] = time.split(":");
  const set = (d: string, h: string, m: string) => onChange(d ? `${d}T${h}:${m}` : "");
  return (
    <div className="datetime">
      <input className="input" type="date" required={required} value={date} onChange={(e) => set(e.target.value, hh, mm)} />
      <div className="datetime-time">
        <TwoDigits label="Hour" max={23} value={hh} disabled={!date} onChange={(h) => set(date, h, mm)} />
        <span className="mute">:</span>
        <TwoDigits label="Minutes" max={59} value={mm} disabled={!date} onChange={(m) => set(date, hh, m)} />
      </div>
      {clearable && date && <button type="button" className="btn btn-ghost btn-sm" title="Clear" onClick={() => onChange("")}><Icon name="close" size={14} /></button>}
    </div>
  );
}
