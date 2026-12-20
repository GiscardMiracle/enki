import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { api, errorText } from "./api";
import type { MyDefense, MyExam, MyResult, StudentAssignment } from "./types";

/** Everything a student's pages show, loaded once by the shell and refreshed when they move around. */
interface StudentData {
  assignments: StudentAssignment[] | null;
  githubLogin: string | null;
  exams: MyExam[] | null;
  defenses: MyDefense[] | null;
  results: MyResult[] | null;
  error: string;
  reload: () => void;
}

const Ctx = createContext<StudentData | null>(null);
const STALE_MS = 20_000;

export function StudentProvider({ children }: { children: ReactNode }) {
  const [assignments, setAssignments] = useState<StudentAssignment[] | null>(null);
  const [githubLogin, setGithubLogin] = useState<string | null>(null);
  const [exams, setExams] = useState<MyExam[] | null>(null);
  const [defenses, setDefenses] = useState<MyDefense[] | null>(null);
  const [results, setResults] = useState<MyResult[] | null>(null);
  const [error, setError] = useState("");
  const loaded = useRef(0);
  const loc = useLocation();

  const reload = useCallback(() => {
    loaded.current = Date.now();
    api.get<{ assignments: StudentAssignment[]; github_login: string | null }>("/api/me/assignments").then((d) => {
      setAssignments(d.assignments);
      setGithubLogin(d.github_login);
      setError("");
    }, (e) => setError(errorText(e)));
    api.get<MyExam[]>("/api/me/exams").then(setExams, () => setExams([]));
    api.get<MyDefense[]>("/api/me/defenses").then(setDefenses, () => setDefenses([]));
    api.get<MyResult[]>("/api/me/results").then(setResults, () => setResults([]));
  }, []);

  useEffect(() => {
    if (Date.now() - loaded.current > STALE_MS) reload();
  }, [loc.pathname, reload]);

  return <Ctx.Provider value={{ assignments, githubLogin, exams, defenses, results, error, reload }}>{children}</Ctx.Provider>;
}

export function useStudent(): StudentData {
  const v = useContext(Ctx);
  if (!v) throw new Error("useStudent outside StudentProvider");
  return v;
}

export const nowSec = () => Date.now() / 1000;

export const isOpen = (a: StudentAssignment, now = nowSec()) => a.due_at > now && !a.locked_at;

export type ExamState = "running" | "open" | "upcoming" | "submitted" | "missed";

/** running: started and still on the clock; open: can be started now; submitted; missed: closed without a start. */
export function examState(e: MyExam, now = nowSec()): ExamState {
  const s = e.session;
  if (s?.submitted_at) return "submitted";
  if (s) return s.ends_at > now ? "running" : "submitted";  // time up = submitted automatically
  if (now < e.opens_at) return "upcoming";
  return now < e.closes_at ? "open" : "missed";
}

export interface PlanEvent {
  key: string;
  kind: "deadline" | "exam" | "defense";
  at: number;
  end?: number;
  title: string;
  detail: string;
  to: string;
}

/** Deadlines, exam windows and defense slots, in time order. */
export function planEvents(d: Pick<StudentData, "assignments" | "exams" | "defenses">): PlanEvent[] {
  const out: PlanEvent[] = [];
  for (const a of d.assignments ?? []) {
    out.push({ key: `a${a.id}`, kind: "deadline", at: a.due_at, title: a.title, to: `/assignments/${a.slug}`,
      detail: a.lock_at_due ? "Deadline · the repository becomes read-only" : "Deadline" });
  }
  for (const e of d.exams ?? []) {
    out.push({ key: `e${e.id}`, kind: "exam", at: e.opens_at, end: e.closes_at, title: e.title, to: `/exams/${e.id}`,
      detail: `Live exam · ${e.minutes} min once started` });
  }
  for (const s of d.defenses ?? []) {
    out.push({ key: `d${s.slug}`, kind: "defense", at: s.starts_at, end: s.starts_at + s.minutes * 60, title: s.title,
      to: "/defenses", detail: `Defense · ${s.minutes} min${s.location ? ` · ${s.location}` : ""}` });
  }
  return out.sort((x, y) => x.at - y.at);
}

/** "83/119" -> 0.697; no score -> 1 for a success, 0 otherwise. */
export function scoreRatio(status: string, score: string | null): number {
  const m = score?.match(/^\s*([\d.]+)\s*\/\s*([\d.]+)/);
  if (m && Number(m[2]) > 0) return Number(m[1]) / Number(m[2]);
  return status === "success" ? 1 : 0;
}

export const scoreTone = (r: number) => (r >= 1 ? "ok" : r >= 0.5 ? "warn" : "ko");
