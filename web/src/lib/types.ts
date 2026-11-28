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
