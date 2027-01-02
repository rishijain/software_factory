# Spec: a self-running factory orchestrator

Status: **agreed** with the engineer on 2027-01-01.
Words in this spec are used as `GLOSSARY.md` defines them. The reasoning behind each rule is in
[the map](map.md) and its tickets.

## 1. What it is

A long-running Python program on the engineer's Mac. It takes work from `factory/queue.md`, drives each job
to its end, publishes it and watches its CI. Ordinary code decides every step; Claude only does each agent's work.

It replaces `/factory next`, `/factory <project> <feature>`, `approve` and `rework`. `/factory init` stays a
Claude Code command. It serves every registered project, 3 jobs at once by default.

**Not in this version:** GitHub issue intake, a server or GitHub Actions host, phone alerts, fixing a red base
branch, and any stack other than Rails.

## 2. Where it lives

Built on a new branch. Old code it doesn't need is removed there; `main` keeps the working factory until the
merge. The untracked `orchestrator/` and `docs/` folders are left alone and are not used.

```
.claude/agents/                 prompts, edited for this (section 7)
.claude/skills/factory/         only init remains
factory/orchestrator/           the program, the image build scripts, tests
factory/queue.md                work handed over        factory/backlog.md  engineer's notes, never read
factory/config.json             settings
factory/projects.json           registry: path, github, base_branch
factory/projects/<p>.md         prose for agents        <p>.toml  declaration, enforced by code
factory/jobs/<id>/              job.json and the job's files (gitignored)
factory/clones/<p>/             the orchestrator's own clone (gitignored)
factory/policy.md, dashboard.html
```

`track.py`, `open_pr.py`, `ci.py`, `dashboard.py` and `screenshot.py` are replaced by parts of the
orchestrator that keep their behaviour. `claim-id.sh`, `factory/ids/` and worktrees go.

Inside the program these are separate parts: **the source** (reads the queue), **job running**, **agent
calling**, **sandboxes**, **publishing and CI**, **dashboard**, and **host** (notifications, keep-awake,
start and restart: everything Mac-only). One implementation of each; no plugin system.

## 3. Commands and settings

`start` (runs in the background), `stop` and `status`. It does not start at login. It restarts itself after a
crash; after 3 crashes in 10 minutes it notifies and stays off.

`start` refuses to run if `sbx` allows any host by default, or if the chosen credential is missing, or if the
credential is an API key and no daily dollar limit is set.

| Setting in `config.json` | Default |
| --- | --- |
| `jobs_at_once` | 3 |
| `credential` | `subscription` (or `api_key`) |
| `daily_usd_limit`, `run_usd_limit` | none; required with `api_key` |
| `max_rounds`, `max_ci_fixes` | 2, 2 |
| `builder_minutes`, `step_minutes` | 60, 20 |
| `sandbox_memory` | 6 GB |
| `dashboard_port` | 8765 |

## 4. Taking work

- Every unchecked line in `queue.md` can start once the file has been unchanged for 30 seconds. The line
  format, including a parent with subtasks and its `→ track` mark, is today's `backlog.md` format.
- A line becomes a job only when a slot is free. It is then marked `- [x] … → <job-id>`.
- Order: jobs waiting for a slot again (answered, CI rework, requested changes, retry), then queue lines top
  to bottom. A line whose track is busy, or whose project is held, is skipped without blocking those below.
- Editing or deleting a line that is already a job changes nothing. A line with the same project and text as
  an unfinished job is skipped and reported.
- Unusable lines (unknown project, not set up, near-misses such as `- [] [app]`) are left as they are and
  shown on the dashboard with the reason.
- A **Pause** switch on the dashboard stops new queue lines only, and survives a restart.
- If a track's PR is merged while subtasks are unfinished, they carry on from the updated base branch into a
  new PR under the same parent. A new parent is needed only once all are done and merged.
- The source hands over project, text, subtasks and origin, and is told when work becomes a job. `job.json`
  records the source. Nothing else may rely on `queue.md` existing.
- Only the engineer puts work in. If anyone else could trigger runs, an API key must be used.

## 5. The life of a job

States: `queued`, `spec`, `build`, `review`, `approval`, `needs-human`, `ready`, then `merged`, `closed` or
`rejected`. Only the last three are final. Only the orchestrator writes `job.json`.

```
queued → spec → build → review ─all pass→ approval ─APPROVE→ publish → ready → merged / closed
                  ▲        │                  │
                  └─changes┘                  └─ESCALATE→ needs-human
```

- The build and review loop, verdicts and approval rules are today's.
- A step that crashes, runs out of time or returns no report is retried once with a fresh session, then
  `needs-human` with the reason.
- After a restart, only the interrupted step is redone; finished reviews are kept. A step interrupted twice
  counts as failed. Interruptions by `stop`, sleep or a limit wait don't count.
- A job gives up its slot and sandboxes whenever it stops running (`needs-human`, `ready`, final). Work is
  saved out first, including half-finished changes. It still holds its track while in `needs-human`.
- Stopping a step (time limit, Stop button, `stop`) means stopping its sandbox. Killing `sbx exec` leaves the
  agent running.
- A job becomes `ready` only once published.

| Why the job is in `needs-human` | Engineer's choices |
| --- | --- |
| Approver escalated, rounds used up, CI still failing, "not this change's fault", base `CLAUDE.md`/`.claude/` changed | Approve, Request changes, Reject |
| A step failed, publishing failed, spending cap for one run reached, stopped by you | Retry (optional note), Reject |
| The change touches CI config | Request changes, Reject |
| CI workflows changed since project approval | Approve the project again, then Retry; or Reject |

Request changes also works on `ready` jobs. Reject works on any unfinished job, except a subtask already
committed to a shared PR (use Request changes). Hold is removed.

## 6. Sandboxes

Every agent, test run and screenshot runs in a Docker Sandbox. Agents are assumed to be possibly hostile.

- **Create:** `sbx create --clone -t <project template> --pull never -m <sandbox_memory> --skills off shell
  <orchestrator's clone>`, then allow only the project's job hosts plus `api.anthropic.com:443`.
  Postgres is started in every new or restarted sandbox.
- **Builder:** one sandbox while the job runs, so its session can be resumed. It is stopped during review and
  approval.
- **Reviewers:** one fresh sandbox per round, shared by the four reviewers running in parallel.
  **Approver:** its own fresh sandbox. A job therefore has one running sandbox at a time.
- **Credential:** a `claude setup-token` token (it lasts a year), or an API key. The engineer saves it once as a
  global `sbx secret set-custom` secret; sandboxes hold only a placeholder, and the orchestrator never handles
  the real value. Never `/login`. Build sandboxes can't use it, because they are not allowed to reach Claude.
  Any other sandbox on the Mac that may reach Claude could use it; this is accepted because the engineer uses
  `sbx` only for the factory.
- **Never reachable:** the engineer's files, SSH keys, GitHub login, the real Claude credential, the Mac,
  the dashboard, the home network, and any unlisted site.

**Images.** A shared base image (Ruby tooling, Postgres, Node, Chrome for Testing **pinned at 157** with its
driver, a `selenium-manager` stand-in, `ruby-advisory-db`, a **pinned Claude Code version**, and without the
Docker and GitHub apt sources). Working build scripts are in [assets/16](assets/16/). Each project gets a
saved template on top, with its Ruby version and gems, built from the base branch only, with no agent or
credential, from `Gemfile`, `Gemfile.lock` and `.ruby-version` alone. It is rebuilt when setup commands or
lockfiles change. If a build fails, only that project is held: the engineer is notified and the log is shown.

## 7. Calling agents

- `claude -p` through `sbx exec`, one session per agent, with `--strict-mcp-config`, `< /dev/null` and
  `stream-json` output. Agents run on the model named in their file (`sonnet`).
- The factory's agents are passed inline with `--agents` (built from their files) and picked with `--agent`, so
  a project's agent of the same name can't replace them. Each tool list includes `StructuredOutput`, or no
  structured result comes back, and the tools are also named with `--tools`.
- The orchestrator copies each step's inputs (job facts, spec, earlier reviews, notes, CI report, list of
  checks red on the base) into a folder in the sandbox outside the clone, and copies its report out.
- Verdicts, the approver's decision and "not this change's fault" come back as structured data
  (`--json-schema`). The orchestrator writes `review-*.md` and `decision.md` from them.
- A run succeeded only if `is_error` is false and the structured result is present. `subtype` alone is not
  enough.
- The builder stages its work and never commits. The orchestrator takes the staged change as a binary patch,
  and applies and stages it in each reviewer and approver sandbox, so `git diff --cached` still works.
- Reviewers and the approver get the base branch's `CLAUDE.md` and `.claude/`. A change to either shows in the
  diff and sends the job to the engineer.
- Prompts stay in `.claude/agents/`, edited for the new paths, structured verdicts and screenshots.

## 8. Output from a sandbox is untrusted

The orchestrator takes only code changes, reports and screenshots. It never takes Git settings or hooks, and
runs no Git hooks. In code, not in a prompt:

- A change to CI config (`.github/`, `.gitlab-ci.yml`, `.circleci/` and the like) is never pushed, and the
  job can't be approved.
- Patch paths must stay inside the project. Reports and screenshots have size limits, and screenshot names
  are short slugs.
- The dashboard shows agent text as text, never as HTML or script.

## 9. Publishing and CI

- The orchestrator alone publishes and watches CI, from its own clones. It runs no git in the engineer's
  working copy, except for a project without GitHub, where it commits and adds the `factory/` branch there.
- Branch names, track behaviour, PR text, screenshots and CI log reports are as today. Pushing is automatic.
  Nothing merges. Nothing relies on a PR being a draft.
- A publishing failure is retried once, then `needs-human`.
- The `ready` notification waits until CI passes, or there is none.
- **Base result:** GitHub's CI results for the commit the job branched from, waiting if they are still
  running. A job fixes only checks, compared by name, that pass there and fail on its PR; a check with no base
  result counts as one to fix. Already-red checks are named in the PR text, dashboard and notification, and
  given to the builder and reviewers. A red base also gets one notification and a mark on the project.
- At most `max_ci_fixes` automatic fixes, then `needs-human`. The fixing agent may instead say its change did
  not cause the failure, which goes to `needs-human` without changing code.
- **Request changes on `ready`:** the running CI result is ignored, fixes are pushed as new commits with no
  force-push, and the fix count restarts. Merging the PR anyway stops the rework.
- A merge conflict is shown and notified only; Request changes sends the job back with the latest base.
- Without GitHub, a merge is noticed when the branch is in the base branch; **Mark merged** covers squashes.

## 10. Limits and cost

- On a usage limit the whole factory waits for the reset, weekly limits included: unfinished work is saved,
  sandboxes are removed, and it resumes by itself. Publishing and CI watching carry on.
- After Claude warns a limit is near (`rate_limit_event`), no new jobs start until it resets.
- It never moves to paid usage by itself and never switches credential.
- With an API key, reaching the daily limit is a limit wait until the next day, or until the engineer raises
  it. A run that hits its own cap goes to `needs-human` with no retry. A Claude Console spend limit backs
  these up, because Claude Code's cost figure is an estimate.

## 11. Dashboard and alerts

Served by the orchestrator, on this machine only, with no login (on a server later: through an SSH tunnel).
It sends requests to the orchestrator and edits no files. It shows jobs, queue lines not yet started and why,
the pause switch, any limit wait and until when, project approvals, template build logs, red bases, and next
steps after a job.

Mac notifications: a job becomes `needs-human` or `ready`, or the whole factory is stuck (for example an
expired sign-in). It keeps a plugged-in Mac awake only while a job is running.

## 12. Setting up a project

`/factory init <project> <path>`, with the scout running in a sandbox: it reads the repo and proposes
`<p>.toml` and `<p>.md`; after approval it verifies the commands. It also reports what CI workflows expose to
`factory/` branches. Projects whose PR workflows hold deploy or production secrets should be fixed first.

```toml
setup = ["apt-get install -y imagemagick libvips-tools", "ruby-build $(cat .ruby-version) /usr/local", "bundle install"]
services = ["postgres"]
setup_hosts = ["ports.ubuntu.com:80", "cache.ruby-lang.org:443", "rubygems.org:443", "index.rubygems.org:443"]
job_hosts = ["rubygems.org:443", "index.rubygems.org:443"]

[env]   # made-up values only
RAILS_ENV = "test"
```

The engineer approves the `.toml` and the CI exposure on the dashboard, and the orchestrator stores exactly
what was approved. After a `.toml` change, new jobs wait and running ones keep the approved version. After a
CI workflow change, jobs carry on but stop before pushing. Tests needing a real key are skipped and listed as
not run.

## 13. Testing, and done

1. Tests of the whole job life with a fake agent, fake sandbox and fake GitHub.
2. Real-sandbox tests without Claude calls, run on request.
3. One real job on a throwaway repo, then the branch is merged.

**Untested assumptions**, to check before building what depends on them
([agent calls and four reviewers in one sandbox](../orchestrator-build/issues/01-check-agent-call-assumptions.md) are checked):

- What a usage limit looks like when it ends a run.
- Memory with three long builds and browser tests; whether 3 jobs stay within Pro limits.

The **API key** path is built but untested; by the engineer's decision it does not hold up completion.
