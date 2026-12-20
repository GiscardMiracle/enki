import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { Markdown } from "../../components/Markdown";
import { Alert, Spinner } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { fullDate } from "../../lib/format";
import { TestResults } from "./Results";

interface Session { started_at: number; ends_at: number; submitted_at: number | null; files: Record<string, string>; flags: number }
interface Exam { id: number; slug: string; title: string; opens_at: number; closes_at: number; minutes: number; now: number; compiler: boolean; starter: string[]; instructions?: string; session: Session | null }
interface RunResult {
  command: string; compiled: boolean; compile_output: string; ran: boolean; output: string;
  exit_code: number | null; timed_out: boolean; truncated: boolean; error: string;
}

const SIGNALS: Record<number, string> = { 6: "abort", 8: "floating point exception", 11: "segmentation fault" };

/** What the console shows after a run: the commands, their output, and how the program ended. */
function Console({ result, valgrind }: { result: RunResult; valgrind: boolean }) {
  if (result.error) return <pre><span className="bad">{result.error}</span></pre>;
  const noMain = /undefined reference to [`']main'/.test(result.compile_output);
  const code = result.exit_code ?? 0;
  let end: ReactNode;
  if (result.timed_out) end = <span className="bad">stopped: it ran for too long (endless loop?)</span>;
  else if (result.truncated) end = <span className="bad">stopped: too much output (endless loop?)</span>;
  else if (code > 128) end = <span className="bad">crashed: {SIGNALS[code - 128] ?? `signal ${code - 128}`}</span>;
  else end = <span className={code === 0 ? "good" : "bad"}>exit code {code}</span>;
  return (
    <pre>
      <span className="cmd">$ {result.command} -o a.out</span>{"\n"}
      {result.compile_output && <>{result.compile_output}{"\n"}</>}
      {!result.compiled && <span className="bad">compilation failed{"\n"}</span>}
      {noMain && <span className="note">To run your functions, create a file with a main function, for example main.c.{"\n"}</span>}
      {result.ran && <>
        <span className="cmd">$ {valgrind ? "valgrind --leak-check=full " : ""}./a.out</span>{"\n"}
        {result.output && <>{result.output}{"\n"}</>}
        {end}
      </>}
    </pre>
  );
}

const clock = (s: number) => {
  const t = Math.max(0, Math.floor(s));
  return `${Math.floor(t / 3600)}:${String(Math.floor((t % 3600) / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
};

/** The exam room: full screen, server-side timer, autosave, every focus loss reported. */
export default function ExamRoom() {
  const { id } = useParams();
  const [exam, setExam] = useState<Exam | null>(null);
  const [error, setError] = useState("");
  const [files, setFiles] = useState<Record<string, string>>({});
  const [active, setActive] = useState("");
  const [left, setLeft] = useState(0);
  const [saved, setSaved] = useState<"saved" | "saving" | "offline">("saved");
  const [warning, setWarning] = useState("");
  const [full, setFull] = useState(!!document.fullscreenElement);
  // No prompt()/confirm(): native dialogs take the focus away and would flag the student.
  const [confirming, setConfirming] = useState(false);
  const [newName, setNewName] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [runState, setRunState] = useState<{ busy: boolean; result: RunResult | null; error: string; valgrind: boolean } | null>(null);
  const [valgrind, setValgrind] = useState(false);
  const skew = useRef(0);            // server time - local time
  const dirty = useRef(false);
  const filesRef = useRef(files);
  filesRef.current = files;

  const load = useCallback(() => api.get<Exam>(`/api/me/exams/${id}`).then((e) => {
    skew.current = e.now - Date.now() / 1000;
    setExam(e);
    if (e.session) { setFiles(e.session.files); setActive((a) => a || Object.keys(e.session!.files)[0] || ""); }
  }, (e) => setError(errorText(e))), [id]);
  useEffect(() => { load(); }, [load]);

  const running = !!exam?.session && !exam.session.submitted_at;
  const report = useCallback((kind: string, detail = "") => {
    api.post(`/api/me/exams/${id}/events`, { kind, detail }).catch(() => undefined);
  }, [id]);

  const submit = useCallback(async (auto = false) => {
    try {
      await api.post(`/api/me/exams/${id}/submit`, { files: filesRef.current });
      if (document.fullscreenElement) await document.exitFullscreen().catch(() => undefined);
      load();
    } catch (e) { if (!auto) setError(errorText(e)); else load(); }
  }, [id, load]);

  // Timer from the server's clock; auto-submit at zero.
  useEffect(() => {
    if (!running || !exam?.session) return;
    const tick = () => {
      const l = exam.session!.ends_at - (Date.now() / 1000 + skew.current);
      setLeft(l);
      if (l <= 0) submit(true);
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [running, exam, submit]);

  // Autosave every 5 s when something changed.
  useEffect(() => {
    if (!running) return;
    const t = setInterval(async () => {
      if (!dirty.current) return;
      dirty.current = false;
      setSaved("saving");
      try { await api.put(`/api/me/exams/${id}/files`, { files: filesRef.current }); setSaved("saved"); }
      catch { dirty.current = true; setSaved("offline"); }
    }, 5000);
    return () => clearInterval(t);
  }, [running, id]);

  // Integrity: focus loss, hidden tab, full-screen exit, paste, connection loss.
  useEffect(() => {
    if (!running) return;
    const flag = (kind: string, msg: string) => { report(kind); setWarning(msg); };
    const onBlur = () => flag("blur", "You left the exam window. This has been recorded.");
    const onVis = () => document.hidden && flag("hidden", "You switched tab or minimized the window. This has been recorded.");
    const onFs = () => { setFull(!!document.fullscreenElement); if (!document.fullscreenElement) flag("fullscreen-exit", "You left full screen. This has been recorded."); };
    const onPaste = (e: ClipboardEvent) => report("paste", String(e.clipboardData?.getData("text").length ?? 0) + " chars");
    const onOff = () => report("offline");
    const beat = setInterval(() => report("heartbeat"), 30_000);
    window.addEventListener("blur", onBlur);
    document.addEventListener("visibilitychange", onVis);
    document.addEventListener("fullscreenchange", onFs);
    document.addEventListener("paste", onPaste);
    window.addEventListener("offline", onOff);
    window.addEventListener("online", () => report("online"));
    const leave = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", leave);
    return () => {
      clearInterval(beat);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("visibilitychange", onVis);
      document.removeEventListener("fullscreenchange", onFs);
      document.removeEventListener("paste", onPaste);
      window.removeEventListener("offline", onOff);
      window.removeEventListener("beforeunload", leave);
    };
  }, [running, report]);

  // Compile and run: the server saves the files first, then runs them in a sandbox.
  const run = useCallback(async () => {
    if (runState?.busy) return;
    setRunState({ busy: true, result: null, error: "", valgrind });
    dirty.current = false;
    try {
      const result = await api.post<RunResult>(`/api/me/exams/${id}/run`, { files: filesRef.current, valgrind });
      setRunState({ busy: false, result, error: "", valgrind });
      setSaved("saved");
    } catch (e) {
      dirty.current = true;
      setRunState({ busy: false, result: null, error: errorText(e), valgrind });
    }
  }, [id, runState, valgrind]);

  async function start() {
    try {
      await document.documentElement.requestFullscreen().catch(() => undefined);
      await api.post(`/api/me/exams/${id}/start`);
      load();
    } catch (e) { setError(errorText(e)); }
  }

  if (error && !exam) return <div className="page"><Alert tone="ko">{error}</Alert></div>;
  if (!exam) return <div className="page"><div className="empty"><Spinner /></div></div>;

  const now = Date.now() / 1000 + skew.current;
  if (!exam.session) {
    const open = now >= exam.opens_at && now < exam.closes_at;
    return (
      <div className="page" style={{ maxWidth: 720 }}>
        <Link to="/exams" className="btn btn-ghost btn-sm" style={{ marginTop: 12 }}><Icon name="arrowLeft" /> Live exams</Link>
        <div className="card card-pad framed stack" style={{ marginTop: 20, textAlign: "center", justifyItems: "center" }}>
          <div className="eyebrow">Live exam</div>
          <h1 className="display" style={{ fontSize: 28 }}>{exam.title}</h1>
          <p className="mute">{exam.minutes} minutes once started · open {fullDate(exam.opens_at)} → {fullDate(exam.closes_at)}</p>
          <Alert tone="gold" icon="alert">
            The exam runs in full screen. Leaving the window, switching tab, leaving full screen or pasting text is recorded
            and shown to the proctors. Your work is saved every 5 seconds and submitted automatically when time is up.
          </Alert>
          {error && <Alert tone="ko">{error}</Alert>}
          <button className="btn btn-gold btn-lg" disabled={!open} onClick={start}><Icon name="hourglass" /> {open ? "Start the exam" : now < exam.opens_at ? "Not open yet" : "Closed"}</button>
        </div>
      </div>
    );
  }

  if (exam.session.submitted_at) {
    return (
      <div className="page" style={{ maxWidth: 720 }}>
        <div className="card card-pad framed stack" style={{ marginTop: 40, textAlign: "center", justifyItems: "center" }}>
          <Icon name="check" size={40} />
          <h1 className="display" style={{ fontSize: 26 }}>Submitted</h1>
          <p className="mute">{exam.title} · {fullDate(exam.session.submitted_at)}</p>
          <Link to="/exams" className="btn">Back to exams</Link>
        </div>
        <div className="card card-pad framed stack" style={{ marginTop: 20 }}>
          <span className="label">Test results</span>
          <TestResults url={`/api/me/exams/${exam.id}/results`} empty="Results appear here once the staff share the test run." />
        </div>
      </div>
    );
  }

  const urgent = left < 300;
  return (
    <div className="exam-room">
      <header className="exam-bar">
        <span className="brand-name gold-text" style={{ fontSize: 16 }}>ENKI</span>
        <b>{exam.title}</b>
        <div className="grow" />
        <span className={`badge ${saved === "offline" ? "badge-ko" : "badge"}`}>{saved === "saving" ? "saving…" : saved === "offline" ? "offline — retrying" : "saved"}</span>
        <span className={`exam-clock ${urgent ? "urgent" : ""}`}>{clock(left)}</span>
        {confirming ? (
          <>
            <span className="small">Submit for good?</span>
            <button className="btn btn-ghost btn-sm" onClick={() => setConfirming(false)}>Keep working</button>
            <button className="btn btn-gold btn-sm" onClick={() => submit()}>Yes, submit</button>
          </>
        ) : <button className="btn btn-gold btn-sm" onClick={() => setConfirming(true)}>Submit</button>}
      </header>
      {!full && <div className="exam-banner"><Icon name="alert" size={16} /> Full screen is required. <button className="btn btn-sm" onClick={() => document.documentElement.requestFullscreen().catch(() => undefined)}>Back to full screen</button></div>}
      {warning && <div className="exam-banner ko"><Icon name="alert" size={16} /> {warning} <button className="btn btn-ghost btn-sm" onClick={() => setWarning("")}>OK</button></div>}
      <div className="exam-body">
        <section className="exam-subject"><Markdown source={exam.instructions || ""} /></section>
        <section className="exam-editor">
          <div className="exam-tabs">
            {Object.keys(files).map((f) => <button key={f} aria-pressed={active === f} onClick={() => { setActive(f); setDeleting(null); }}>{f}</button>)}
            {newName === null ? <button title="New file" onClick={() => setNewName("")}><Icon name="plus" size={14} /></button> : (
              <form onSubmit={(e) => {
                e.preventDefault();
                const name = newName.trim();
                if (name && !files[name]) { setFiles({ ...files, [name]: "" }); setActive(name); dirty.current = true; }
                setNewName(null);
              }}>
                <input className="input input-mono" autoFocus value={newName} placeholder="src/utils.c" style={{ height: 30, width: 180 }}
                  onChange={(e) => setNewName(e.target.value)} onBlur={() => setNewName(null)} />
              </form>
            )}
            <div className="exam-tools">
              {active && !exam.starter.includes(active) && (deleting === active ? (
                <>
                  <span className="small">Delete {active}?</span>
                  <button className="btn btn-ghost btn-sm" onClick={() => setDeleting(null)}>Keep it</button>
                  <button className="btn btn-sm" onClick={() => {
                    const next = { ...files };
                    delete next[active];
                    setFiles(next); setActive(Object.keys(next)[0] ?? ""); setDeleting(null); dirty.current = true;
                  }}><Icon name="trash" size={14} /> Delete</button>
                </>
              ) : <button className="btn btn-ghost btn-sm" title={`Delete ${active}`} onClick={() => setDeleting(active)}><Icon name="trash" size={14} /></button>)}
              {exam.compiler && <>
                <label><input type="checkbox" checked={valgrind} onChange={(e) => setValgrind(e.target.checked)} /> valgrind</label>
                <button className="btn btn-gold btn-sm" disabled={runState?.busy} onClick={run} title="Compile and run (Ctrl+Enter)">
                  {runState?.busy ? <Spinner /> : <Icon name="play" size={14} />} Run
                </button>
              </>}
            </div>
          </div>
          <textarea
            className="exam-code" spellCheck={false} value={files[active] ?? ""} disabled={!active}
            onChange={(e) => { setFiles({ ...files, [active]: e.target.value }); dirty.current = true; }}
            onKeyDown={(e) => {
              if (exam.compiler && e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); return; }
              if (e.key === "Tab") {
                e.preventDefault();
                const t = e.currentTarget, s = t.selectionStart, v = t.value;
                const next = v.slice(0, s) + "    " + v.slice(t.selectionEnd);
                setFiles({ ...files, [active]: next }); dirty.current = true;
                requestAnimationFrame(() => { t.selectionStart = t.selectionEnd = s + 4; });
              }
            }}
          />
          {exam.compiler && runState && (
            <div className="exam-console">
              <div className="exam-console-head">
                <Icon name="terminal" size={14} /> Console
                <span className="grow" />
                <button className="btn btn-ghost btn-sm" onClick={() => setRunState(null)} title="Close"><Icon name="close" size={14} /></button>
              </div>
              {runState.busy ? <pre><span className="note">Compiling and running…</span></pre>
                : runState.error ? <pre><span className="bad">{runState.error}</span></pre>
                : runState.result && <Console result={runState.result} valgrind={runState.valgrind} />}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
