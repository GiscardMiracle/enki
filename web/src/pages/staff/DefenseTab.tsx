import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Icon } from "../../components/Icon";
import { Alert, Avatar, Confirm, Drawer, Empty, Spinner, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fromLocalInput, fullDate, fullName, slugify } from "../../lib/format";
import type { Criterion, DefensePayload, DefenseSlot } from "../../lib/types";

const time = (t: number) => new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Defense of one assignment: settings (rubric), slots, grading, publication. */
export default function DefenseTab({ aid }: { aid: number }) {
  const { can } = useAuth();
  const toast = useToast();
  const [d, setD] = useState<DefensePayload | null>(null);
  const [settings, setSettings] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const [grading, setGrading] = useState<DefenseSlot | null>(null);
  const [confirm, setConfirm] = useState<null | "publish" | "unpublish">(null);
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

  return (
    <div>
      <div className="toolbar" style={{ borderTop: "1px solid var(--line)" }}>
        <span className="small mute"><Icon name="info" size={14} /> {d.defense.location || "No location"} · {d.defense.rubric.length} criteria ·{" "}
          {d.defense.rubric.reduce((s, r) => s + r.max, 0)} points · {graded}/{d.slots.length} graded</span>
        <div className="grow" />
        {published ? <span className="badge badge-gold badge-dot">results published</span> : <span className="badge">results hidden</span>}
        {manage && <button className="btn btn-sm" onClick={() => setSettings(true)}><Icon name="edit" /> Rubric</button>}
        {manage && d.unscheduled > 0 && <button className="btn btn-sm" onClick={() => setScheduling(true)}><Icon name="hourglass" /> Schedule {d.unscheduled}</button>}
        {can("results.publish") && (published
          ? <button className="btn btn-sm" onClick={() => setConfirm("unpublish")}>Hide results</button>
          : <button className="btn btn-sm btn-gold" disabled={!graded} onClick={() => setConfirm("publish")}><Icon name="sparkle" /> Publish results</button>)}
      </div>
      {!d.slots.length ? (
        <Empty title="No slot yet">{d.unscheduled} student{d.unscheduled === 1 ? "" : "s"} to schedule.</Empty>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Slot</th><th>Student</th><th>Evaluator</th><th>Result</th><th className="shrink" /></tr></thead>
            <tbody>
              {d.slots.map((s) => (
                <tr key={s.id}>
                  <td className="nowrap small">{time(s.starts_at)}<div className="mute">{s.minutes} min</div></td>
                  <td><div className="person"><Avatar first={s.first_name} last={s.last_name} github={s.github_login} size={30} />
                    <div><b>{fullName(s)}</b><span>{s.username}</span></div></div></td>
                  <td className="small">{s.evaluator_first ? `${s.evaluator_first} ${s.evaluator_last}` : <span className="mute">—</span>}</td>
                  <td>
                    {s.status === "graded" ? <span className="badge badge-ok">{s.total} / {s.max}</span>
                      : s.status === "absent" ? <span className="badge badge-ko">absent</span> : <span className="badge">to grade</span>}
                  </td>
                  <td className="shrink">{can("defenses.grade") && <button className="btn btn-sm" onClick={() => setGrading(s)}><Icon name="star" /> {s.status === "scheduled" ? "Grade" : "Edit"}</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {settings && <SettingsDrawer aid={aid} initial={d.defense} onClose={() => setSettings(false)} onDone={load} />}
      {scheduling && <ScheduleDrawer aid={aid} staff={d.staff} count={d.unscheduled} onClose={() => setScheduling(false)} onDone={load} />}
      {grading && <GradeDrawer aid={aid} slot={grading} rubric={d.defense.rubric} onClose={() => setGrading(null)} onDone={load} />}
      {confirm && (
        <Confirm title={confirm === "publish" ? "Publish the results?" : "Hide the results again?"} action={confirm === "publish" ? "Publish" : "Hide"}
          body={confirm === "publish" ? "Each student sees their own grade and feedback, never anyone else's. Private notes stay private." : "Students no longer see their grade and feedback."}
          onClose={() => setConfirm(null)}
          onConfirm={() => api.post(`/api/assignments/${aid}/defense/${confirm}`).then(() => { toast(confirm === "publish" ? "Results published" : "Results hidden", "ok"); load(); }, (e) => toast(errorText(e), "ko"))} />
      )}
    </div>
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
        <label className="field"><span>First slot</span><input className="input" type="datetime-local" required value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></label>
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
