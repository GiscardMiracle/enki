<p align="center"><img src="docs/emblem.png" alt="ENKI" width="520"></p>

<p align="center"><b>ENKI</b> — <i>Where Knowledge Becomes Skill.</i><br>
A coding practice and assessment platform: staff publish assignments, students submit through GitHub,
tests run on <a href="#agora-results">Agora</a>, results and defense feedback come back to each student.</p>

---

## Status

| Area | State |
|------|-------|
| Accounts (one by one, CSV import with preview), invitations, password reset | ✅ done |
| Groups (student promotions, staff groups with permissions and scope), RBAC | ✅ done |
| Owner account, "no group yet" screen, light/dark themes | ✅ done |
| Staff dashboard: deadlines, items needing attention, latest test runs, defenses, exams, activity | ✅ done |
| Student space: home, planning, assignments, live exams, defenses, results, guide | ✅ done |
| GitHub App: sign-in with GitHub, one secret team + one repo per student per assignment | ✅ done |
| Assignments (Markdown instructions, opening date, deadline, automatic read-only lock) | ✅ done |
| Defenses: rubric, slots, grading, feedback published on demand | ✅ done |
| Defense slots under full control: add, move, evaluator, cancel a grading, delete, bulk actions | ✅ done |
| Agora results published to students (signed webhook) | ✅ done |
| Live exams: full screen, server timer, autosave, focus-loss flags, proctor board, ZIP export | ✅ done |
| Exam submissions pushed to GitHub, tested by Agora, results shown to students | ✅ done |
| Exam room compiler: compile and run C files (gcc, valgrind) in a Docker sandbox | ✅ done |
| Email notifications (assignment opened, defense scheduled, results published, exam scheduled) | ✅ done |
| Command line: create and update assignments and exams from a folder (`tools/enki_cli.py`) | ✅ done |

## Stack

```
Caddy (HTTPS) ── uvicorn :8090 ── FastAPI (enki/)  ── SQLite WAL (data/enki.db)
                                   └─ serves web/dist (React + TypeScript + Vite)
```

One process, one SQLite file: it sits comfortably next to Agora on the same VPS.

## Access model

- **No sign-up.** Only staff with the `users.manage` permission create accounts.
- Each account has a **kind**: `staff` or `student`. The kind alone gives nothing.
- **Groups give access.** Until an account belongs to at least one group of its kind, it only sees
  *"Your tablet is not yet inscribed"*.
  - *Student groups* (`students-2031`…) receive assignments, exams and defenses.
  - *Staff groups* (`evaluators`, `admins`…) carry permissions and can be limited to some student groups (scope).
- **The owner** has every permission. Nobody else can edit, deactivate or delete the owner.
- Nobody can grant (or remove) a permission they do not hold: no privilege escalation through groups.

| Permission | Allows |
|------------|--------|
| `users.manage` | create, edit, deactivate accounts |
| `groups.manage` | create groups, manage members |
| `assignments.manage` | create and edit assignments |
| `defenses.manage` / `defenses.grade` | schedule defenses / grade and give feedback |
| `results.publish` | publish results to students |
| `exams.manage` / `exams.proctor` | create live exams / watch them and review flags |
| `integrations.manage` | configure GitHub and Agora |

### Accounts

- Username defaults to `firstname.lastname`, lowercase, accents removed (`Éloïse Lefèvre` → `eloise.lefevre`,
  `Jean Éric De La Fontaine` → `jean-eric.de-la-fontaine`); duplicates get a number (`jean.dupont2`).
- Each account stores its full name, email and GitHub username.
- New accounts receive an activation link (valid 72 h) to choose their password. Without SMTP configured,
  the link is shown to the admin, who hands it over.
- Deactivating an account signs it out everywhere and keeps its history.

### CSV import

Header row required, comma or semicolon separated, UTF-8:

```csv
first_name,last_name,email,github,username,groups
Jean,Dupont,jean.dupont@example.com,jdupont,,students-2031
Éloïse,Lefèvre,eloise@example.com,eloise-l,,
```

`username` and `groups` (slugs separated by spaces or `|`) are optional; French headers (`prénom`, `nom`) work too.
The upload is always previewed first: every row shows its future username or its error. Valid rows are created on confirm.

## Development

Requirements: Python ≥ 3.12 with [uv](https://docs.astral.sh/uv/), Node ≥ 20.

```bash
uv sync                                   # backend deps
(cd web && npm install)                   # frontend deps

# backend on :8090 (creates the owner at first start)
ENKI_OWNER_EMAIL=me@example.com ENKI_OWNER_PASSWORD=change-me-please \
  uv run uvicorn enki.main:app --reload --port 8090

# frontend with hot reload on :5173 (proxies /api to :8090)
cd web && npm run dev
```

Tests and checks:

```bash
uv run pytest -q
cd web && npm run typecheck && npm run build
```

Lost the owner password: `cd /opt/enki && sudo -u enki .venv/bin/python -m enki.owner`.

## Deployment (same VPS as Agora)

The frontend is built on your machine and shipped with the release, so the server needs no Node; `uv` brings its own
Python 3.12 whatever the system Python is.

```bash
# on your machine: build, then send what is committed + web/dist to ~/enki-release on the server
ENKI_DEPLOY_HOST=user@server ENKI_DEPLOY_SSH_KEY=~/.ssh/key.pem bash deploy/push.sh

# on the server
cd ~/enki-release && sudo bash deploy/install.sh   # 1st run: creates /opt/enki/.env and stops
sudo nano /opt/enki/.env                            # ENKI_BASE_URL, ENKI_OWNER_*, ENKI_GITHUB_*, SMTP…
sudo bash deploy/install.sh                         # installs the systemd unit and starts ENKI on 127.0.0.1:8090
```

Then add the block of [`deploy/Caddyfile`](deploy/Caddyfile) (with your domain) to `/etc/caddy/Caddyfile`, reload Caddy,
and point the DNS record of your ENKI domain to the server. Caddy fetches the HTTPS certificate by itself.

GitHub App key: `sudo install -o enki -g enki -m 600 <key>.pem /opt/enki/data/github-app.pem`.
Agora on the same server reaches ENKI locally: `AGORA_ENKI_URL=http://127.0.0.1:8090`, with
`AGORA_ENKI_SECRET` equal to `ENKI_AGORA_SECRET` (generated in `/opt/enki/.env` at the first install).

Exam room compiler (optional): set `ENKI_RUN_IMAGE=agora-runner:latest` (Agora's runner image, already on the server)
in `/opt/enki/.env`, then run `install.sh` again: it adds the `enki` user to the `docker` group. Like Agora, the
service can then start containers, which is root-equivalent on the host.

Updating: run `deploy/push.sh` again, then `sudo bash deploy/install.sh` on the server (data and `.env` are kept).

## Design

Ancient tech: hammered gold on lapis night (dark), lapis ink on clay tablet (light).
Cinzel for display, Inter for text, JetBrains Mono for code. No green anywhere: success is lapis blue,
partial is amber, failure is carnelian. Tokens live in [`web/src/styles/tokens.css`](web/src/styles/tokens.css).

## Student space

Students get their own menu, with a counter next to the entries that need them:

- **Home**: the exam open right now (if any), next deadline, latest score, next defense, what is coming up, a to-do
  list (invitation to accept, deadline within 48 h, defense within 48 h, missing GitHub username) and the latest results.
- **Planning**: deadlines, exam windows and defense slots grouped by day (upcoming or past), with a month calendar.
- **Assignments**: in progress and closed, each with its repository state, countdown and latest score.
- **Live exams**: open now, upcoming, past (with the score once tested).
- **Defenses**: upcoming and past slots, grades and feedback once published.
- **Results**: the latest test run of every assignment and exam (score, coding style, number of runs) and the defense
  grades (`GET /api/me/results`).
- **Guide**: SSH key, invitations, pushing, test results, exam rules, defenses.

## Assignments and GitHub

ENKI acts on the organization through its own **GitHub App** (no personal token): short-lived installation tokens,
least privilege, every action signed by the app. The same app powers **Sign in with GitHub**: GitHub proves the
person's identity and ENKI matches it to the account whose GitHub username an admin entered (then remembers the
numeric GitHub id, so a later rename on GitHub keeps working). Unknown GitHub users cannot get in.

Life of an assignment:

1. **Draft** — title, slug, Markdown instructions, opening date, deadline, student groups, optional template repository.
   Nothing reaches GitHub or students.
2. **Publish** — ENKI creates the secret team `AI-ENKI-<slug>` and adds the staff with a GitHub username whose
   staff groups cover those promotions.
3. **Opening** (immediately, or at the opening date) — for every student of the groups: a private repository
   `AI-ENKI-<slug>-<firstname.lastname>` (empty with a README, or generated from the template), attached to the team,
   and an invitation with **write** access to that student only. Students see the assignment, a link to accept the
   invitation and the clone command.
4. **Deadline** — every student's access switches to **read-only** (pending invitations too). Moving the deadline later
   gives write access back; *Lock now* / *Unlock* do it by hand.
5. **Archive or delete** — *Archive* hides it and keeps everything. *Delete* (the slug must be typed) removes the
   assignment from ENKI with its defense and test results, and by default its repositories and its team on GitHub,
   deleted in the background by the worker; *Keep the repositories and the team on GitHub* leaves GitHub untouched.

Students who join a promotion later, or whose GitHub username is filled in later, get their repository automatically.

How it works: requests never call GitHub. They write tasks into a durable queue (`gh_tasks`); a single background
worker runs them in order (GitHub asks integrations to create content serially), retries network errors, 5xx and
rate limits with backoff, and records permanent failures (unknown GitHub user, missing template…) on the repository
row, where staff see them and can *Retry*. A reconciliation pass every minute creates what is missing, applies the
deadline lock and notices accepted invitations. Restarting ENKI loses nothing.

### GitHub App setup

The **Integrations** page shows the live status and this guide with the exact URLs to paste.

1. Organization settings → Developer settings → GitHub Apps → **New GitHub App**.
   Homepage `https://enki.example.com`, callback URL `https://enki.example.com/api/auth/github/callback`,
   webhook inactive, installable **only on this account**.
2. Permissions (everything else *No access*):
   - Repository → **Administration**: read & write (create and delete repositories, collaborators and their access)
   - Repository → **Contents**: read & write (template generation, exam submissions)
   - Repository → **Metadata**: read-only
   - Organization → **Members**: read & write (assignment teams)
   - Organization → **Administration**: read-only, optional (lets the Integrations page verify the base permission)
3. Generate a **private key** and a **client secret**; install the app on the organization (all repositories).
4. On the server: `sudo install -o enki -g enki -m 600 <key>.pem /opt/enki/data/github-app.pem`, fill the
   `ENKI_GITHUB_*` variables in `/opt/enki/.env`, `sudo systemctl restart enki`.
5. Organization → Member privileges: base permission **No permission**; members cannot create repositories.

## Defenses

On an assignment's **Defense** tab: a location and a rubric (criteria with their maximum), then *Schedule* creates one
slot per student without one (by last name or random, minutes per student, break between, optional evaluator).
Evaluators grade each criterion, write feedback for the student and a private note for staff, or mark the student absent.
*Publish results* shows each student **their own** grade, the detail per criterion and the feedback; never the private
note, never anyone else's result. *Hide results* takes them back.

Staff keep full control of the slots:

- **one slot**: *Add a slot* for a student without one; edit its date, length and evaluator; cancel its grading (back to
  "to grade": points, absence and feedback cleared, the private note kept); delete it (the student is back among the
  students without a slot);
- **a selection** (checkboxes): shift by N minutes (negative to bring forward), set the evaluator, swap two slots, cancel
  the gradings, delete;
- **the whole defense**: the trash button deletes the rubric, every slot and every grade.

A slot whose evaluator has another slot at the same time is flagged. Students are emailed when their slot is created,
moved or cancelled (only if it was still to come); each action can skip the email. A cancelled grading is never shown
to the student, even after publication. Every change is in the audit log.

## Agora results

Agora can publish a build to ENKI: *show to students* on its run buttons and on scheduled runs.
Once the build ends, Agora POSTs it to `/api/integrations/agora/results`, signed with the shared secret:

```
X-Enki-Timestamp: <unix seconds>
X-Enki-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>.<raw body>">
```

Deliveries older than 5 minutes are refused, the same build is stored once, and the repository name
(`AI-ENKI-<assignment or exam>-<firstname.lastname>`) tells ENKI which student it belongs to. The student sees the score,
failed tests by section and coding-style counts on the assignment page; the full output only if the Agora job allows it.
Set the same random value in `ENKI_AGORA_SECRET` (ENKI) and `AGORA_ENKI_SECRET` (Agora), and `AGORA_ENKI_URL` to ENKI's URL.

## Email notifications

With SMTP configured (`ENKI_SMTP_*` in `.env`), students receive an email when:

- an assignment opens for them (deadline, repository name, or a warning when their GitHub username is missing),
- their defense slot is scheduled or moved (date, length, location),
- defense results are published (only graded or absent students),
- a live exam is published for their promotion, or its dates or duration change.

Each mail is written to an outbox in the same transaction as its event and sent in the background, retried with
backoff (5 attempts); a unique key per event means nobody receives the same mail twice. Dates are written in
`ENKI_TZ` (for example `Europe/Paris`). Without SMTP, nothing is queued and activation links are shown to the admin.
Agora runs do not send mail (scheduled runs would flood inboxes): students see them on ENKI.

## Live exams

A browser cannot prevent someone from leaving a window; it can notice it. The exam room asks for full screen and reports
every window blur, hidden tab, full-screen exit, paste and lost connection; the server timestamps each event and counts
the flags. The subject is only revealed once the student starts. The timer is the server's: each student gets
`duration` minutes from their start, capped by the closing time, saves are refused afterwards (30 s of network slack)
and the work is submitted automatically at zero. Work is saved every 5 seconds.

Proctors follow a live board (time left, flags, last save, connection) with each student's timeline, and download every
submission as one ZIP (`<username>/<files>`, plus `flags.csv` and each student's event log).

A session whose time is over is closed by the server even if the browser never came back: the last save is the
submission. Every submission is then pushed (one commit) to its own private repository
`AI-ENKI-<exam>-<firstname.lastname>` in the exam's secret team `AI-ENKI-<exam>`, so Agora tests exams like assignments
and the student finds the shared results on the exam page. Students get no access to these repositories, and they need
no GitHub username. The board shows each push (link, error with *Retry*) and the latest Agora score. Exams and
assignments share the slug namespace, since both name repositories.

### Compiler

An exam can let students compile and run their work (*Compiler* in the exam editor). *Run* (or Ctrl+Enter) saves the
files, compiles every `.c` file with `gcc -Wall -Wextra`, runs `./a.out`, optionally under valgrind, and shows the
compiler and program output in a console under the editor. Each run is a throw-away container of `ENKI_RUN_IMAGE`,
sandboxed like Agora's runs: no network, nothing mounted from the host (the files go in as a tar on stdin, the program
reads `/dev/null`), read-only root, nobody user, every capability dropped, 256 MB, 1 CPU, 64 processes, 64 MB `/tmp`,
5 s for the program (15 s under valgrind), 64 KB of output. `ENKI_RUN_PARALLEL` runs go at once (4 by default), one per
student. Students can delete the files they created (a test `main.c`, for example) but not the starter files. Runs
appear in the proctors' timeline ("ran the code") and are not flags. Without `ENKI_RUN_IMAGE` the server
answers that no compiler is configured.

*Delete* on an exam (the slug must be typed once someone has started) removes it with its sessions and results, and by
default its repositories and team on GitHub.

## Command line

`tools/enki_cli.py` (Python standard library only) creates and updates assignments and exams through the ENKI API,
and their Agora jobs through the Agora API, from a folder holding the subject, the test files and an `enki.toml`:

```toml
kind = "assignment"        # or "exam"
slug = "my-strings"
title = "Strings"
summary = "One line shown in the list"    # assignments
subject = "subject.md"     # Markdown instructions, in the folder
groups = ["tek1"]          # student groups, by slug or name
minutes = 60               # exams: duration, compiler, starter files from the folder
compiler = true
starter = ["histogram.c"]

[agora]                    # optional: the Agora job
name = "Strings"           # default: the title (the job is found by its name)
folder = "Tek1"            # default: the root; an existing job keeps its folder unless given
files = ["tests.sh", "main.c"]
timeout = 120
style_check = true
full_output = true         # students may read the full output on ENKI
```

```bash
python3 tools/enki_cli.py login            # once per server: asks for the address and the password,
python3 tools/enki_cli.py login agora      #   keeps them and the session in ~/.cache/enki-cli
python3 tools/enki_cli.py groups           # the group slugs
python3 tools/enki_cli.py push --dry-run   # every assignments/*/enki.toml, nothing changed
python3 tools/enki_cli.py push             # create or update all of them
python3 tools/enki_cli.py push assignments/my-strings   # or only some folders
python3 tools/enki_cli.py push --sync      # also sync the Agora jobs' repositories from GitHub (slow)
```

On ENKI it only handles the content (title, summary, instructions, starter files, duration, compiler). A new
assignment or exam is created as a draft with placeholder dates; an existing one keeps its dates, groups and status.
Dates, groups and publication are set in ENKI.

On Agora the job is created or updated (command, timeout, style check, full output) and its files are uploaded.
With `--sync`, its repositories are also synced from GitHub with the pattern `<prefix>-<slug>-*` in ENKI's
organization (it can take minutes; the repositories exist once the assignment is published). Schedules are set in
Agora.
