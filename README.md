# Software factory

A program that takes features for separate projects and turns them into reviewed changes for you to merge.
You add a line to a queue; it writes a spec, builds, reviews, gets an approver's decision, opens a pull request
and watches CI. Ordinary code decides every step, and Claude only does each agent's work, in a Docker Sandbox.

This repo is the **home**. It holds the program, the agents, the policy and the job state, but none of the
project code. The words used here are defined in [GLOSSARY.md](GLOSSARY.md).

## How it works

```
 factory/queue.md ──► orchestrator takes a line when a slot is free
                                │
                                ▼
                        ┌─────────────┐
                        │ spec-writer │ ──► spec.md (acceptance criteria, risks)
                        └──────┬──────┘
                               ▼
                        ┌─────────────┐
                  ┌───► │   builder   │ ──► code + tests (staged only), build.md, screenshots
                  │     └──────┬──────┘
                  │            ▼
                  │   security · UX · UI · code      4 reviewers in parallel
                  │            │
                  │  CHANGES,  │  all PASS
                  └── rounds ──┤
                      left     ▼
                          ┌──────────┐  ESCALATE
                          │ approver │ ──────────► needs-human ──► you
                          └────┬─────┘
                       APPROVE ▼
                  publish: commit, push, pull request ──► ready ──► merged / closed (by you)
                                                            │
                                              CI fails ──► back to the builder (2 times)
```

When the review rounds are used up, a step fails or CI keeps failing, the job waits in `needs-human` for you.

## Set up

It runs on a Mac, with Docker Sandboxes (`sbx`), a signed-in `gh` for projects on GitHub, and Python 3.11 or
later; the one that comes with macOS is older.
```sh
brew install python@3.12
sbx policy init deny-all     # once: sandboxes reach nothing unless a rule says so
claude setup-token           # once: then save the token it prints, which the orchestrator never sees
sbx secret set-custom -g --host api.anthropic.com --env CLAUDE_CODE_OAUTH_TOKEN --value-stdin
```
Then, for each project once, `/factory init <project> /absolute/path/to/repo` in Claude Code, or:
```sh
python3.12 factory/orchestrator init <project> [path]
```
and approve the project on the dashboard.

## Use
Once, from this repo, make `orchestrator` a command (`~/.local/bin` must be on your `PATH`):
```sh
ln -s "$PWD/bin/orchestrator" ~/.local/bin/orchestrator
```
Then, from any folder:
```sh
orchestrator start          # in the background, on your subscription
orchestrator status
orchestrator stop
```
Then add lines to the queue (below) and watch the dashboard at http://localhost:8765. To try the
program without Claude or Docker, `start --fake` commits a made-up file to a `factory/` branch of the project.

### The queue
Add `- [ ] [<project>] <feature>` lines to `factory/queue.md`. A line is taken once the file has been unchanged for
30 seconds and a slot is free (`jobs_at_once`, 3 by default); until then you can reword, reorder or delete it. Jobs
you have answered get a slot first, then lines from the top. A line that can't start is left as it is, with the
reason on the dashboard, and doesn't hold up those below. That includes a repeat of an unfinished job.
**Pause new work** on the dashboard stops new lines only, and stays on across restarts.

While it runs it serves a dashboard at http://localhost:8765 (`dashboard_port` in `factory/config.json`), to this
machine only. It shows jobs, verdicts, reasons, next steps and queue lines not yet started. Open a job to decide:

| The job | You can |
| --- | --- |
| is running | Stop, Reject |
| waits because the approver escalated or the review rounds are used up | Approve, Request changes, Reject |
| waits because a step or publishing failed, or you stopped it | Retry (with an optional note), Reject |
| is `ready` | Request changes (pushed as a new commit), Reject (closes its pull request) |
| is `ready` without GitHub | also Mark merged, for a squash merge |

A subtask already committed to its track's branch has no Reject.

A job that needs you or is `ready` also shows what the builder captured, if it changed the UI.

### Tracks
Subtasks indented under a parent (`- [ ] [app] Checkout`, then `  - [ ] add cart page`) make a track, written
`→ track checkout` on the parent. They run one at a time, each on top of the last, on one branch and pull request.
A track waits while one of its jobs needs you. CI is followed on the newest subtask, against what is red on the base
branch. Request changes on an earlier one adds its fix on top. If you merge before they are all done, the rest go
on from the base branch into a new pull request (`factory/checkout-2`). If you close it unmerged, or add subtasks
after everything is done and merged, they wait: put them under a new parent.

### Images and templates
A project says what it needs and may reach in `factory/projects/<project>.toml` (copy `_template.toml`). From
it the orchestrator builds a shared base image and, on top, that project's template, using only the base
branch's `Gemfile`, `Gemfile.lock` and `.ruby-version`. A template is rebuilt when the setup commands, setup
hosts or those files change. A failed build holds only that project; the dashboard shows why and the log.

`init` has the repo scout, in a sandbox, propose the project's `.toml` and `.md`. You approve the `.toml` and
what CI exposes to `factory/` branches on the dashboard; the commands are then verified. Jobs use exactly what
you approved: after a `.toml` change new ones wait, and after a CI workflow change they stop before pushing.

### Publishing
A project is on GitHub if its repo's `origin` is, or `projects.json` names it (`"github": "owner/repo"`). The
orchestrator clones it from GitHub, branches from GitHub's base branch, pushes `factory/<id>` and opens the pull
request with the screenshots, using your signed-in `gh`. It runs no git in your working copy. Without GitHub it
commits and adds the `factory/<id>` branch to your repo. Nothing is merged or force-pushed. The job is `ready` once
published, and ends when you merge or close the pull request (checked every 30 seconds), or when the branch is in
your base branch. With `start --fake`, nothing is sent to GitHub.

### CI
For each `ready` pull request the orchestrator reads CI every 30 seconds. A check that fails there and did not fail
on the commit the job branched from sends the job back to the builder, with the failed GitHub Actions logs, at most
`max_ci_fixes` times (`factory/config.json`); the fix is pushed on top. Then, or if there is no log to read, or the
builder says the failure is not its change's doing, the job waits for you: Approve, Request changes or Reject.
CI passing or your Request changes starts the count again. Merging or closing the pull request stops any rework.

Checks already failing on the base are left alone, and named in the pull request and on the dashboard, which also
marks a project whose base branch is red. A merge conflict is only shown; Request changes brings the job onto the
latest base, and pushes the result as a merge commit.

An answered job waits for a slot, ahead of new queue lines, and carries on from where it stopped. Your notes are in
its `rework.md`, which the agents read.

Whatever comes out of a sandbox is checked in code (`factory/orchestrator/guards.py`):
- A change to CI config is never pushed. The job stops after the build, and you can only Request changes or Reject.
- A change with paths or symlinks leading out of the project, or to Git's submodule settings, is refused.
- Reviewers and the approver see the base branch's `CLAUDE.md` and `.claude/`. A change to them, or to a file they
  bring in, waits for you even if the approver approves.
- Patches, reports, screenshots and command output have size limits.

Each agent's full output is in `factory/jobs/<id>/logs/`, and what the builder captured in `screenshots/`.

It logs to `factory/orchestrator.log`.

### Notifications and keep-awake
A Mac notification says when a job needs you, when it is `ready` (for a pull request, once CI passes or there is
none; a cancelled CI run says nothing), when a project's template fails to build, when a base branch turns red, and
when the whole factory is stuck: a sign-in that stopped working, work it can't take, or 3 crashes. Allow
notifications for Script Editor in System Settings if none appear. While a job is running, a plugged-in Mac is kept
awake (`caffeinate`); on battery it sleeps as usual. `start --fake` does neither.

### Settings and limits
`factory/config.json`; leave a setting out to get its default.

| Setting | Default |
| --- | --- |
| `jobs_at_once` | 3 |
| `credential` | `subscription` (or `api_key`) |
| `daily_usd_limit`, `run_usd_limit` | none; required with `api_key` |
| `max_rounds`, `max_ci_fixes` | 2, 2 |
| `builder_minutes`, `step_minutes` | 60, 20 |
| `sandbox_memory` | `6g` |
| `dashboard_port` | 8765 |

On a usage limit the factory saves unfinished work, waits for the reset and carries on by itself; publishing and
CI watching don't wait. After Claude warns that a limit is near, no new jobs start. It never moves to paid usage
or switches credential. With `api_key`, save `ANTHROPIC_API_KEY` in place of the token above; reaching the daily
limit waits until the next day or until you raise it.

### Restarts
Running jobs carry on after `stop`, a crash or a reboot (the orchestrator does not start at login). Only the step
that was cut off is done again; finished reviews are kept, and a half-finished build is saved and handed to a new
sandbox. The orchestrator restarts itself after a crash. After 3 crashes in 10 minutes it stays off, and `status`
says why. A step that crashes have cut off twice waits for you (Retry or Reject); `stop` and sleep don't count.

## Layout
```
.claude/agents/             the agents' prompts
.claude/skills/factory/     /factory init
factory/
  orchestrator/             the program, the image build scripts, tests
  queue.md                  work handed over          backlog.md   your notes, never read
  config.json  policy.md    settings; the rules every agent reads
  projects.json             registry: name -> { path, github, base_branch }
  projects/<p>.md  <p>.toml facts for the agents; what the project needs and may reach, enforced by code
  jobs/<id>/                job.json and the job's files (gitignored)
  clones/<p>/               the orchestrator's own clone (gitignored)
```
The design is in the [spec](.scratch/orchestrator/spec.md).

## Tests
```sh
python3.12 -m unittest discover -s factory/orchestrator/tests
python3.12 factory/orchestrator build <project>      # try a declaration out
FACTORY_REAL_SANDBOX=/path/to/rails/app python3.12 factory/orchestrator/tests/test_real_sandbox.py -v
```
