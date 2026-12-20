import { useState } from "react";
import { Link } from "react-router-dom";
import { Countdown } from "../../components/Countdown";
import { Icon } from "../../components/Icon";
import { Alert, Empty, Spinner } from "../../components/ui";
import { dayKey, dayLabel, dayPhrase, shortDay, span, timeOf } from "../../lib/format";
import { nowSec, planEvents, useStudent, type PlanEvent } from "../../lib/student";

const KIND: Record<PlanEvent["kind"], string> = { deadline: "Deadline", exam: "Live exam", defense: "Defense" };

function EventBadge({ e }: { e: PlanEvent }) {
  const now = nowSec();
  if (e.kind === "deadline") return <Countdown due={e.at} />;
  if (e.end && e.at <= now && now < e.end) return <span className="badge badge-ko badge-dot">now</span>;
  if (e.at > now) return <span className="badge badge-lapis">in {span(e.at - now)}</span>;
  return <span className="badge">past</span>;
}

/** One line of the agenda: time, colour of its kind, title, what it is. */
export function EventRow({ e, showDay }: { e: PlanEvent; showDay?: boolean }) {
  const until = e.kind === "exam" && e.end ? ` · open until ${timeOf(e.end)}${dayKey(e.end) === dayKey(e.at) ? "" : ` ${dayPhrase(e.end)}`}` : "";
  return (
    <Link to={e.to} className={`dash-row ev ev-${e.kind}`}>
      <div className="ev-time">
        {showDay && <span className="mute small">{shortDay(e.at)}</span>}
        <b>{timeOf(e.at)}</b>
      </div>
      <span className="ev-bar" />
      <div className="grow" style={{ minWidth: 0 }}>
        <b>{e.title}</b>
        <div className="mute small">{e.detail}{until}</div>
      </div>
      <EventBadge e={e} />
    </Link>
  );
}

const startOfToday = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d.getTime() / 1000; };

function MonthCalendar({ events, month, setMonth, day, setDay }: {
  events: PlanEvent[]; month: Date; setMonth: (d: Date) => void; day: string | null; setDay: (d: string | null) => void;
}) {
  const byDay = new Map<string, Set<PlanEvent["kind"]>>();
  for (const e of events) {
    const k = dayKey(e.at);
    byDay.set(k, (byDay.get(k) ?? new Set()).add(e.kind));
  }
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(first);
  start.setDate(1 - ((first.getDay() + 6) % 7)); // back to Monday
  const cells = Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
  const today = dayKey(Date.now() / 1000);
  const shift = (n: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));

  return (
    <div className="card card-pad">
      <div className="cal-head">
        <button className="btn btn-ghost btn-icon btn-sm" onClick={() => shift(-1)} aria-label="Previous month"><Icon name="chevronLeft" /></button>
        <b className="grow" style={{ textAlign: "center" }}>{month.toLocaleDateString("en-GB", { month: "long", year: "numeric" })}</b>
        <button className="btn btn-ghost btn-icon btn-sm" onClick={() => shift(1)} aria-label="Next month"><Icon name="chevronRight" /></button>
      </div>
      <div className="cal">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <span key={d} className="cal-dow">{d}</span>)}
        {cells.map((c) => {
          const k = dayKey(c.getTime() / 1000);
          const kinds = byDay.get(k);
          return (
            <button key={k} className={`cal-day ${c.getMonth() !== month.getMonth() ? "out" : ""} ${k === today ? "today" : ""}`}
              aria-pressed={day === k} onClick={() => setDay(day === k ? null : k)} title={kinds ? [...kinds].map((x) => KIND[x]).join(", ") : undefined}>
              {c.getDate()}
              <span className="cal-dots">{[...(kinds ?? [])].map((x) => <i key={x} className={`ev-${x}`} />)}</span>
            </button>
          );
        })}
      </div>
      <div className="cal-legend">
        {(Object.keys(KIND) as PlanEvent["kind"][]).map((k) => <span key={k} className={`ev-${k}`}><i /> {KIND[k]}</span>)}
      </div>
    </div>
  );
}

export default function Planning() {
  const data = useStudent();
  const [view, setView] = useState<"upcoming" | "past">("upcoming");
  const [month, setMonth] = useState(() => { const t = new Date(); return new Date(t.getFullYear(), t.getMonth(), 1); });
  const [day, setDay] = useState<string | null>(null);
  const loading = !data.assignments || !data.exams || !data.defenses;
  const all = planEvents(data);
  const t0 = startOfToday();

  const list = day ? all.filter((e) => dayKey(e.at) === day)
    : view === "upcoming" ? all.filter((e) => (e.end ?? e.at) >= t0)
    : all.filter((e) => (e.end ?? e.at) < t0).reverse();
  const groups: [string, PlanEvent[]][] = [];
  for (const e of list) {
    const k = dayKey(e.at);
    if (groups.at(-1)?.[0] === k) groups.at(-1)![1].push(e);
    else groups.push([k, [e]]);
  }

  return (
    <div className="page page-wide">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Workspace</div>
          <h1>Planning</h1>
          <p>Your deadlines, exams and defenses, in one calendar.</p>
        </div>
      </div>
      {data.error && <Alert tone="ko">{data.error}</Alert>}
      <div className="plan">
        <div className="stack" style={{ gap: 18 }}>
          <div className="row">
            {day ? (
              <>
                <b className="grow">{dayLabel(new Date(`${day}T12:00`).getTime() / 1000)}</b>
                <button className="btn btn-sm" onClick={() => setDay(null)}><Icon name="close" /> Show all</button>
              </>
            ) : (
              <div className="seg" role="group" aria-label="Show">
                <button aria-pressed={view === "upcoming"} onClick={() => setView("upcoming")}>Upcoming</button>
                <button aria-pressed={view === "past"} onClick={() => setView("past")}>Past</button>
              </div>
            )}
          </div>
          {loading ? <div className="empty"><Spinner /></div> : !groups.length ? (
            <div className="card">
              <Empty title={day ? "Nothing that day" : view === "upcoming" ? "Nothing planned" : "Nothing yet"}>
                {day ? "No deadline, exam or defense on this day." : view === "upcoming"
                  ? "Deadlines, exams and defenses appear here as soon as the ENKI team schedules them."
                  : "Past deadlines, exams and defenses are listed here."}
              </Empty>
            </div>
          ) : groups.map(([k, evs]) => (
            <section key={k} className="card panel">
              <header className="panel-head">
                <h3>{dayLabel(evs[0].at)}</h3>
                {["Today", "Tomorrow", "Yesterday"].includes(dayLabel(evs[0].at)) && (
                  <span className="mute small">{new Date(evs[0].at * 1000).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</span>
                )}
              </header>
              <div className="panel-body">{evs.map((e) => <EventRow key={e.key} e={e} />)}</div>
            </section>
          ))}
        </div>
        <aside className="plan-side">
          <MonthCalendar events={all} month={month} setMonth={setMonth} day={day} setDay={setDay} />
        </aside>
      </div>
    </div>
  );
}
