import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Icon } from "../../components/Icon";
import { Alert, Avatar, Confirm, DateTimeInput, Drawer, Empty, Spinner, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fromLocalInput, fullDate, fullName, slugify, toLocalInput } from "../../lib/format";
import type { Criterion, DefensePayload, DefenseSlot } from "../../lib/types";

type Ask =
  | { kind: "publish" | "unpublish" | "delete-defense" }
  | { kind: "delete" | "reset"; slot: DefenseSlot }
  | { kind: "bulk-delete" | "bulk-reset" };

/** Slots whose evaluator has another slot at the same time. */
function conflicts(slots: DefenseSlot[]): Set<number> {
  const out = new Set<number>();
  for (const a of slots) {
    for (const b of slots) {
      if (a.id !== b.id && a.evaluator_id && a.evaluator_id === b.evaluator_id
        && a.starts_at < b.starts_at + b.minutes * 60 && b.starts_at < a.starts_at + a.minutes * 60) out.add(a.id);
    }
  }
  return out;
}

const time = (t: number) => new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Defense of one assignment: settings (rubric), slots, grading, publication. */
export default function DefenseTab({ aid }: { aid: number }) {
  const { can } = useAuth();
  const toast = useToast();
  const [d, setD] = useState<DefensePayload | null>(null);
  const [settings, setSettings] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const [grading, setGrading] = useState<DefenseSlot | null>(null);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [slotForm, setSlotForm] = useState<DefenseSlot | "new" | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [notifyStudents, setNotifyStudents] = useState(true);
  const [shift, setShift] = useState(15);
  const [bulkEvaluator, setBulkEvaluator] = useState("");
  const load = useCallback(() => api.get<DefensePayload>(`/api/assignments/${aid}/defense`).then(setD, (e) => toast(errorText(e), "ko")), [aid, toast]);
  useEffect(() => { load(); }, [load]);

  if (!d) return <div className="empty"><Spinner /></div>;
  const manage = can("defenses.manage");

  if (!d.defense) {
    return (
      <>
        <Empty title="No defense planned" action={manage && <button className="btn btn-gold" onClick={() => setSettings(true)}><Icon name="plus" /> Plan the defense</button>}>
          Define a grading rubric, then generate one slot per student.
        </Empty>
        {settings && <SettingsDrawer aid={aid} initial={null} onClose={() => setSettings(false)} onDone={load} />}
      </>
    );
  }

  const graded = d.slots.filter((s) => s.status !== "scheduled").length;
  const published = !!d.defense.published_at;
  const clash = conflicts(d.slots);
  const sel = selected.filter((id) => d.slots.some((s) => s.id === id));
  const base = `/api/assignments/${aid}/defense`;

  const done = (msg: string) => { toast(msg, "ok"); load(); };
  const fail = (e: unknown) => toast(errorText(e), "ko");
  const bulk = (action: string, extra: object, msg: string) =>
    api.post(`${base}/slots/bulk`, { ids: sel, action, notify: notifyStudents, ...extra }).then(() => { setSelected([]); done(msg); }, fail);
  const toggle = (id: number) => setSelected(sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]);
  const mailNote = (one: boolean) => (
    <label className="check" style={{ marginTop: 12 }}>
      <input type="checkbox" checked={notifyStudents} onChange={(e) => setNotifyStudents(e.target.checked)} />
      {one ? "Email the student if the slot was still to come" : "Email the students whose slot was still to come"}
    </label>
  );

  return (
    <div>
      <div className="toolbar" style={{ borderTop: "1px solid var(--line)" }}>
        <span className="small mute"><Icon name="info" size={14} /> {d.defense.location || "No location"} · {d.defense.rubric.length} criteria ·{" "}
          {d.defense.rubric.reduce((s, r) => s + r.max, 0)} points · {graded}/{d.slots.length} graded</span>
        <div className="grow" />
        {published ? <span className="badge badge-gold badge-dot">results published</span> : <span className="badge">results hidden</span>}
        {manage && <button className="btn btn-sm" onClick={() => setSettings(true)}><Icon name="edit" /> Rubric</button>}
        {manage && d.unscheduled > 0 && <button className="btn btn-sm" onClick={() => setSlotForm("new")}><Icon name="plus" /> Add a slot</button>}
        {manage && d.unscheduled > 0 && <button className="btn btn-sm" onClick={() => setScheduling(true)}><Icon name="hourglass" /> Schedule {d.unscheduled}</button>}
        {can("results.publish") && (published
          ? <button className="btn btn-sm" onClick={() => setAsk({ kind: "unpublish" })}>Hide results</button>
          : <button className="btn btn-sm btn-gold" disabled={!graded} onClick={() => setAsk({ kind: "publish" })}><Icon name="sparkle" /> Publish results</button>)}
        {manage && <button className="btn btn-sm btn-danger btn-icon" title="Delete the defense" aria-label="Delete the defense"
          onClick={() => setAsk({ kind: "delete-defense" })}><Icon name="trash" /></button>}
      </div>
      {manage && sel.length > 0 && (
        <div className="toolbar" style={{ borderTop: "1px solid var(--line)", background: "var(--bg-2)", flexWrap: "wrap" }}>
          <b className="small">{sel.length} selected</b>
          <span className="row" style={{ gap: 6 }}>
            <input className="input" type="number" step={5} value={shift} style={{ width: 80, height: 32 }} onChange={(e) => setShift(Number(e.target.value))} aria-label="Minutes" />
            <button className="btn btn-sm" disabled={!shift} onClick={() => bulk("shift", { minutes: shift }, `Moved by ${shift} min`)}>Shift (min)</button>
          </span>
          <span className="row" style={{ gap: 6 }}>
            <select className="select" style={{ height: 32 }} value={bulkEvaluator} onChange={(e) => setBulkEvaluator(e.target.value)} aria-label="Evaluator">
              <option value="">Nobody</option>
              {d.staff.map((s) => <option key={s.id} value={s.id}>{s.first_name} {s.last_name}</option>)}
            </select>
            <button className="btn btn-sm" onClick={() => bulk("evaluator", { evaluator_id: bulkEvaluator ? Number(bulkEvaluator) : null }, "Evaluator set")}>Set evaluator</button>
          </span>
          {sel.length === 2 && <button className="btn btn-sm" onClick={() => bulk("swap", {}, "Slots swapped")}><Icon name="refresh" /> Swap</button>}
          {can("defenses.grade") && <button className="btn btn-sm" onClick={() => setAsk({ kind: "bulk-reset" })}>Cancel gradings</button>}
          <button className="btn btn-sm btn-danger" onClick={() => setAsk({ kind: "bulk-delete" })}><Icon name="trash" /> Delete</button>
          <div className="grow" />
          <label className="check small"><input type="checkbox" checked={notifyStudents} onChange={(e) => setNotifyStudents(e.target.checked)} /> Email students</label>
          <button className="btn btn-ghost btn-sm" onClick={() => setSelected([])}>Clear</button>
        </div>
      )}
      {!d.slots.length ? (
        <Empty title="No slot yet">{d.unscheduled} student{d.unscheduled === 1 ? "" : "s"} to schedule.</Empty>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr>
              {manage && <th className="shrink"><label className="check" aria-label="Select all"><input type="checkbox" checked={sel.length === d.slots.length}
                onChange={(e) => setSelected(e.target.checked ? d.slots.map((s) => s.id) : [])} /></label></th>}
              <th>Slot</th><th>Student</th><th>Evaluator</th><th>Result</th><th className="shrink" />
            </tr></thead>
            <tbody>
              {d.slots.map((s) => (
                <tr key={s.id}>
                  {manage && <td className="shrink"><label className="check" aria-label={`Select ${s.username}`}><input type="checkbox" checked={sel.includes(s.id)} onChange={() => toggle(s.id)} /></label></td>}
                  <td className="nowrap small">{time(s.starts_at)}<div className="mute">{s.minutes} min</div></td>
                  <td><div className="person"><Avatar first={s.first_name} last={s.last_name} github={s.github_login} size={30} />
                    <div><b>{fullName(s)}</b><span>{s.username}</span></div></div></td>
                  <td className="small">
                    {s.evaluator_first ? `${s.evaluator_first} ${s.evaluator_last}` : <span className="mute">—</span>}
                    {clash.has(s.id) && <div style={{ color: "var(--ko)" }}><Icon name="alert" size={13} /> overlaps another slot</div>}
                  </td>
                  <td>
                    {s.status === "graded" ? <span className="badge badge-ok">{s.total} / {s.max}</span>
                      : s.status === "absent" ? <span className="badge badge-ko">absent</span> : <span className="badge">to grade</span>}
                  </td>
                  <td className="shrink nowrap">
                    <div className="row" style={{ gap: 6, justifyContent: "flex-end" }}>
                      {can("defenses.grade") && <button className="btn btn-sm" onClick={() => setGrading(s)}><Icon name="star" /> {s.status === "scheduled" ? "Grade" : "Edit"}</button>}
                      {can("defenses.grade") && s.status !== "scheduled" && <button className="btn btn-sm btn-ghost btn-icon" title="Cancel the grading" aria-label="Cancel the grading"
                        onClick={() => setAsk({ kind: "reset", slot: s })}><Icon name="refresh" /></button>}
                      {manage && <button className="btn btn-sm btn-ghost btn-icon" title="Edit the slot" aria-label="Edit the slot" onClick={() => setSlotForm(s)}><Icon name="edit" /></button>}
                      {manage && <button className="btn btn-sm btn-ghost btn-icon" title="Delete the slot" aria-label="Delete the slot"
                        onClick={() => setAsk({ kind: "delete", slot: s })}><Icon name="trash" /></button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {settings && <SettingsDrawer aid={aid} initial={d.defense} onClose={() => setSettings(false)} onDone={load} />}
      {scheduling && <ScheduleDrawer aid={aid} staff={d.staff} count={d.unscheduled} onClose={() => setScheduling(false)} onDone={load} />}
      {grading && <GradeDrawer aid={aid} slot={grading} rubric={d.defense.rubric} onClose={() => setGrading(null)} onDone={load} />}
      {slotForm && <SlotDrawer aid={aid} slot={slotForm === "new" ? null : slotForm} payload={d} onClose={() => setSlotForm(null)} onDone={load} />}
      {ask?.kind === "publish" && <Confirm title="Publish the results?" action="Publish" onClose={() => setAsk(null)}
        body="Each student sees their own grade and feedback, never anyone else's. Private notes stay private."
        onConfirm={() => api.post(`${base}/publish`).then(() => done("Results published"), fail)} />}
      {ask?.kind === "unpublish" && <Confirm title="Hide the results again?" action="Hide" onClose={() => setAsk(null)}
        body="Students no longer see their grade and feedback."
        onConfirm={() => api.post(`${base}/unpublish`).then(() => done("Results hidden"), fail)} />}
      {ask?.kind === "reset" && <Confirm title={`Cancel the grading of ${fullName(ask.slot)}?`} action="Cancel the grading" danger onClose={() => setAsk(null)}
        body="The slot goes back to “to grade”: points, absence and feedback are cleared. The private note is kept."
        onConfirm={() => api.post(`${base}/slots/${ask.slot.id}/reset`).then(() => done("Grading cancelled"), fail)} />}
      {ask?.kind === "delete" && <Confirm title={`Delete the slot of ${fullName(ask.slot)}?`} action="Delete" danger onClose={() => setAsk(null)}
        body={<>The student goes back to the students without a slot{ask.slot.status !== "scheduled" ? ", and their grade is lost" : ""}.{mailNote(true)}</>}
        onConfirm={() => api.del(`${base}/slots/${ask.slot.id}?notify=${notifyStudents}`).then(() => done("Slot deleted"), fail)} />}
      {ask?.kind === "bulk-reset" && <Confirm title={`Cancel ${sel.length} grading${sel.length === 1 ? "" : "s"}?`} action="Cancel the gradings" danger onClose={() => setAsk(null)}
        body="The selected slots go back to “to grade”: points, absences and feedback are cleared. Private notes are kept."
        onConfirm={() => bulk("reset", {}, "Gradings cancelled")} />}
      {ask?.kind === "bulk-delete" && <Confirm title={`Delete ${sel.length} slot${sel.length === 1 ? "" : "s"}?`} action="Delete" danger onClose={() => setAsk(null)}
        body={<>These students go back to the students without a slot, with their grades.{mailNote(false)}</>}
        onConfirm={() => bulk("delete", {}, "Slots deleted")} />}
      {ask?.kind === "delete-defense" && <Confirm title="Delete the whole defense?" action="Delete the defense" danger onClose={() => setAsk(null)}
        body={<>The rubric, the {d.slots.length} slot{d.slots.length === 1 ? "" : "s"} and every grade are deleted. Nobody is emailed.</>}
        onConfirm={() => api.del(base).then(() => done("Defense deleted"), fail)} />}
    </div>
  );
}

/** Add a slot for a student without one, or change a slot's time, length and evaluator. */
function SlotDrawer({ aid, slot, payload, onClose, onDone }: {
  aid: number; slot: DefenseSlot | null; payload: DefensePayload; onClose: () => void; onDone: () => void;
}) {
  const toast = useToast();
  const last = payload.slots.reduce((m, s) => Math.max(m, s.starts_at + s.minutes * 60), 0);
  const [f, setF] = useState({
    student: slot ? "" : String(payload.students[0]?.id ?? ""),
    start: toLocalInput(slot?.starts_at ?? (last || null)),
    minutes: slot?.minutes ?? payload.slots[payload.slots.length - 1]?.minutes ?? 20,
    evaluator: slot?.evaluator_id ? String(slot.evaluator_id) : "",
    notify: true,
  });
  const [error, setError] = useState("");
  const start = fromLocalInput(f.start);
  const evaluator = f.evaluator ? Number(f.evaluator) : null;
  const overlap = start && evaluator ? payload.slots.find((s) => s.id !== slot?.id && s.evaluator_id === evaluator
    && start < s.starts_at + s.minutes * 60 && s.starts_at < start + f.minutes * 60) : undefined;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!start) { setError("Pick a date and time."); return; }
    try {
      if (slot) {
        await api.patch(`/api/assignments/${aid}/defense/slots/${slot.id}`, {
          starts_at: start, minutes: f.minutes, notify: f.notify, ...(evaluator ? { evaluator_id: evaluator } : { clear_evaluator: true }),
        });
      } else {
        await api.post(`/api/assignments/${aid}/defense/slots`, {
          user_id: Number(f.student), starts_at: start, minutes: f.minutes, evaluator_id: evaluator, notify: f.notify,
        });
      }
      toast(slot ? "Slot updated" : "Slot added", "ok"); onDone(); onClose();
    } catch (err) { setError(errorText(err)); }
  }

  return (
    <Drawer title={slot ? `Slot of ${fullName(slot)}` : "Add a slot"} subtitle={slot ? slot.username : `${payload.students.length} student${payload.students.length === 1 ? "" : "s"} without a slot.`} onClose={onClose}
      footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button><button className="btn btn-gold" form="slot-form">{slot ? "Save" : "Add"}</button></>}>
      <form id="slot-form" className="stack" onSubmit={submit}>
        {error && <Alert tone="ko">{error}</Alert>}
        {!slot && (
          <label className="field"><span>Student</span>
            <select className="select" required value={f.student} onChange={(e) => setF({ ...f, student: e.target.value })}>
              {payload.students.map((u) => <option key={u.id} value={u.id}>{u.last_name} {u.first_name} · {u.username}</option>)}
            </select></label>
        )}
        <div className="field"><span>Date and time</span><DateTimeInput value={f.start} required defaultTime="09:00" onChange={(v) => setF({ ...f, start: v })} /></div>
        <label className="field"><span>Minutes</span><input className="input" type="number" min={5} max={240} value={f.minutes} onChange={(e) => setF({ ...f, minutes: Number(e.target.value) })} /></label>
        <label className="field"><span>Evaluator</span>
          <select className="select" value={f.evaluator} onChange={(e) => setF({ ...f, evaluator: e.target.value })}>
            <option value="">Nobody yet</option>
            {payload.staff.map((s) => <option key={s.id} value={s.id}>{s.first_name} {s.last_name}</option>)}
          </select></label>
        {overlap && <Alert tone="gold" icon="alert">This evaluator already has {fullName(overlap)} at {time(overlap.starts_at)}.</Alert>}
        <label className="check"><input type="checkbox" checked={f.notify} onChange={(e) => setF({ ...f, notify: e.target.checked })} />
          {slot ? "Email the student if the date or length changes" : "Email the student their slot"}</label>
      </form>
    </Drawer>
  );
}

function SettingsDrawer({ aid, initial, onClose, onDone }: { aid: number; initial: DefensePayload["defense"]; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [location, setLocation] = useState(initial?.location ?? "");
  const [rubric, setRubric] = useState<Criterion[]>(initial?.rubric.length ? initial.rubric : [
    { key: "functionality", label: "Functionality", max: 10 }, { key: "code_quality", label: "Code quality", max: 5 }, { key: "explanations", label: "Explanations", max: 5 },
  ]);
  const [error, setError] = useState("");
  const set = (i: number, patch: Partial<Criterion>) => setRubric(rubric.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api.put(`/api/assignments/${aid}/defense`, { location, rubric });
      toast("Defense saved", "ok"); onDone(); onClose();
    } catch (err) { setError(errorText(err)); }
  }

  return (
    <Drawer title="Defense settings" subtitle="The rubric the evaluators fill in." onClose={onClose}
      footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button><button className="btn btn-gold" form="def-form">Save</button></>}>
      <form id="def-form" className="stack" onSubmit={submit}>
        {error && <Alert tone="ko">{error}</Alert>}
        <label className="field"><span>Location</span><input className="input" value={location} placeholder="Room 204, or a video link" onChange={(e) => setLocation(e.target.value)} /></label>
        <div className="field"><span>Rubric · {rubric.reduce((s, r) => s + (Number(r.max) || 0), 0)} points</span>
          {rubric.map((r, i) => (
            <div key={i} className="row">
              <input className="input grow" required value={r.label} placeholder="Criterion"
                onChange={(e) => set(i, { label: e.target.value, key: initial?.rubric.some((x) => x.key === r.key) ? r.key : slugify(e.target.value).replace(/-/g, "_") || `c${i}` })} />
              <input className="input" type="number" min={0.5} step={0.5} required value={r.max} style={{ width: 90 }} onChange={(e) => set(i, { max: Number(e.target.value) })} />
              <button type="button" className="btn btn-ghost btn-icon" aria-label="Remove" onClick={() => setRubric(rubric.filter((_, j) => j !== i))}><Icon name="close" /></button>
            </div>
          ))}
          <button type="button" className="btn btn-sm" style={{ justifySelf: "start" }}
            onClick={() => setRubric([...rubric, { key: `c${Date.now() % 100000}`, label: "", max: 5 }])}><Icon name="plus" /> Criterion</button>
        </div>
      </form>
    </Drawer>
  );
}

function ScheduleDrawer({ aid, staff, count, onClose, onDone }: { aid: number; staff: DefensePayload["staff"]; count: number; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({ start: "", minutes: 20, gap: 5, evaluator: "", order: "name" });
  const [error, setError] = useState("");
  const start = fromLocalInput(f.start);
  const end = start ? start + count * (f.minutes + f.gap) * 60 : null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!start) { setError("Pick the first slot."); return; }
    try {
      const r = await api.post<{ created: number }>(`/api/assignments/${aid}/defense/schedule`, {
        start, minutes: f.minutes, gap: f.gap, order: f.order, evaluator_id: f.evaluator ? Number(f.evaluator) : null,
      });
      toast(`${r.created} slots created`, "ok"); onDone(); onClose();
    } catch (err) { setError(errorText(err)); }
  }

  return (
    <Drawer title="Schedule the defenses" subtitle={`${count} student${count === 1 ? "" : "s"} without a slot.`} onClose={onClose}
      footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button><button className="btn btn-gold" form="sched-form">Create slots</button></>}>
      <form id="sched-form" className="stack" onSubmit={submit}>
        {error && <Alert tone="ko">{error}</Alert>}
        <div className="field"><span>First slot</span><DateTimeInput value={f.start} required defaultTime="09:00" onChange={(v) => setF({ ...f, start: v })} /></div>
        <div className="grid-2">
          <label className="field"><span>Minutes per student</span><input className="input" type="number" min={5} max={240} value={f.minutes} onChange={(e) => setF({ ...f, minutes: Number(e.target.value) })} /></label>
          <label className="field"><span>Break between</span><input className="input" type="number" min={0} max={120} value={f.gap} onChange={(e) => setF({ ...f, gap: Number(e.target.value) })} /></label>
        </div>
        <label className="field"><span>Evaluator</span>
          <select className="select" value={f.evaluator} onChange={(e) => setF({ ...f, evaluator: e.target.value })}>
            <option value="">Decide later</option>
            {staff.map((s) => <option key={s.id} value={s.id}>{s.first_name} {s.last_name}</option>)}
          </select></label>
        <div className="field"><span>Order</span>
          <div className="seg"><button type="button" aria-pressed={f.order === "name"} onClick={() => setF({ ...f, order: "name" })}>By last name</button>
            <button type="button" aria-pressed={f.order === "random"} onClick={() => setF({ ...f, order: "random" })}>Random</button></div></div>
        {end && <Alert tone="gold" icon="hourglass">Last slot ends {fullDate(end)}.</Alert>}
      </form>
    </Drawer>
  );
}

function GradeDrawer({ aid, slot, rubric, onClose, onDone }: { aid: number; slot: DefenseSlot; rubric: Criterion[]; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [grades, setGrades] = useState<Record<string, string>>(Object.fromEntries(rubric.map((r) => [r.key, slot.grades[r.key]?.toString() ?? ""])));
  const [feedback, setFeedback] = useState(slot.feedback);
  const [note, setNote] = useState(slot.private_note);
  const [error, setError] = useState("");
  const total = rubric.reduce((s, r) => s + (Number(grades[r.key]) || 0), 0);
  const max = rubric.reduce((s, r) => s + r.max, 0);

  async function save(status: "graded" | "absent") {
    try {
      const g = Object.fromEntries(Object.entries(grades).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]));
      await api.put(`/api/assignments/${aid}/defense/slots/${slot.id}/grade`, { status, grades: status === "absent" ? {} : g, feedback, private_note: note });
      toast(status === "absent" ? "Marked absent" : "Grade saved", "ok"); onDone(); onClose();
    } catch (err) { setError(errorText(err)); }
  }

  return (
    <Drawer title={fullName(slot)} subtitle={`${time(slot.starts_at)} · ${slot.username}`} onClose={onClose}
      footer={<>
        <button className="btn btn-danger" style={{ marginRight: "auto" }} onClick={() => save("absent")}>Absent</button>
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-gold" onClick={() => save("graded")}>Save · {total} / {max}</button>
      </>}>
      <div className="stack">
        {error && <Alert tone="ko">{error}</Alert>}
        {rubric.map((r) => (
          <label key={r.key} className="row" style={{ justifyContent: "space-between", padding: "8px 0", borderBottom: "1px solid var(--line)" }}>
            <span>{r.label}</span>
            <span className="row" style={{ gap: 8 }}>
              <input className="input" type="number" min={0} max={r.max} step={0.25} value={grades[r.key]} style={{ width: 90, textAlign: "right" }}
                onChange={(e) => setGrades({ ...grades, [r.key]: e.target.value })} />
              <span className="mute small" style={{ width: 40 }}>/ {r.max}</span>
            </span>
          </label>
        ))}
        <label className="field"><span>Feedback for the student</span>
          <textarea className="textarea" value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder="Shown to the student once results are published." /></label>
        <label className="field"><span>Private note</span>
          <textarea className="textarea" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Staff only, never shown to the student." /></label>
      </div>
    </Drawer>
  );
}
