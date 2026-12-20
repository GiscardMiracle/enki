export type Role = "owner" | "staff" | "student" | "pending";
export type Kind = "staff" | "student";

export interface User {
  id: number;
  username: string;
  first_name: string;
  last_name: string;
  email: string;
  github_login: string | null;
  kind: Kind;
  is_owner: boolean;
  active: boolean;
  has_password: boolean;
  created_at: number;
  last_login: number | null;
  groups?: number[];
}

export interface Me {
  user: User;
  role: Role;
  permissions: string[];
  groups: number[];
}

export interface Group {
  id: number;
  slug: string;
  name: string;
  kind: "students" | "staff";
  description: string;
  members: number;
  permissions: string[];
  scope: number[];
  created_at: number;
}

export interface Member {
  id: number;
  username: string;
  first_name: string;
  last_name: string;
  email: string;
  github_login: string | null;
  kind: Kind;
  active: number;
  added_at: number;
}

export interface InviteResult {
  id?: number;
  username: string;
  email?: string;
  mailed: boolean;
  link: string | null;
}

export type RepoState = "queued" | "invited" | "active" | "locked" | "error" | "no-github";

export interface Assignment {
  id: number;
  slug: string;
  title: string;
  summary: string;
  description?: string;
  starts_at: number | null;
  due_at: number;
  lock_at_due: number;
  template_repo: string;
  status: "draft" | "published" | "archived";
  team_slug: string | null;
  locked_at: number | null;
  groups: number[];
  students: number;
  repos: Record<string, number>;
  created_at: number;
  updated_at: number;
}

export interface RepoRow {
  id: number;
  name: string;
  url: string | null;
  state: RepoState;
  error: string | null;
  updated_at: number;
  user_id: number;
  username: string;
  first_name: string;
  last_name: string;
  github_login: string | null;
}

export interface AssignmentDetail extends Omit<Assignment, "repos"> {
  description: string;
  repos: RepoRow[];
  pending_tasks: number;
  team_error: string | null;
  team_url: string | null;
  prefix: string;
}

export interface StudentAssignment {
  id: number;
  slug: string;
  title: string;
  summary: string;
  description?: string;
  starts_at: number | null;
  due_at: number;
  lock_at_due: number;
  locked_at: number | null;
  repo: { name: string; url: string | null; state: RepoState; invitation_url?: string } | null;
}

export interface Criterion { key: string; label: string; max: number }

export interface DefenseSlot {
  id: number;
  user_id: number;
  username: string;
  first_name: string;
  last_name: string;
  github_login: string | null;
  starts_at: number;
  minutes: number;
  evaluator_id: number | null;
  evaluator_first: string | null;
  evaluator_last: string | null;
  status: "scheduled" | "graded" | "absent";
  grades: Record<string, number>;
  feedback: string;
  private_note: string;
  total?: number;
  max?: number;
}

export interface DefensePayload {
  defense: { location: string; rubric: Criterion[]; published_at: number | null } | null;
  slots: DefenseSlot[];
  staff: { id: number; first_name: string; last_name: string }[];
  unscheduled: number;
  students: { id: number; username: string; first_name: string; last_name: string }[];
}

export interface MyDefense {
  slug: string;
  title: string;
  starts_at: number;
  minutes: number;
  location: string;
  status: string;
  published_at: number | null;
  result: null | {
    status: "graded" | "absent" | "scheduled";
    total: number;
    max: number;
    feedback: string;
    criteria: { label: string; max: number; points: number | null }[];
  };
}

export interface TestResult {
  id: number;
  job: string;
  status: "success" | "failed" | "timeout" | "error" | "cancelled";
  score: string | null;
  failed: [string, string][];
  style: { major: number; minor: number; info: number } | null;
  commit_sha: string | null;
  has_log: boolean;
  finished_at: number;
}

export interface MyExam {
  id: number;
  slug: string;
  title: string;
  opens_at: number;
  closes_at: number;
  minutes: number;
  session: { started_at: number; ends_at: number; submitted_at: number | null } | null;
}

/** Latest test run of one assignment (ref = slug) or exam (ref = id). */
export interface MyResult {
  kind: "assignment" | "exam";
  ref: string;
  title: string;
  id: number;
  job: string;
  status: TestResult["status"];
  score: string | null;
  style: TestResult["style"];
  finished_at: number;
  runs: number;
}
