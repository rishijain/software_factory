# Software factory

A Claude Code loop that works across separate project repos: feature → spec → build → 4 parallel reviews → approver → ready for the engineer.

This repo is the **home**. It holds the agents, the policy and the job state, but none of the project code.
Each project stays its own git repo (history intact); the factory registers it and works in git worktrees of it.

## How it works

### Main pipeline
```
 /factory <project> <feature>        or  /factory next (reads backlog.md)
                │
                ▼
   ORCHESTRATOR (your Claude session, following SKILL.md)
   claims a job id, creates a git worktree on branch factory/<id>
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
   │   ┌──────────┬──────┬──────┬──────┐
   │   │ security │  UX  │  UI  │ code │   4 reviewers in parallel
   │   └────┬─────┴──┬───┴──┬───┴──┬───┘
   │        └────────┴──┬───┴──────┘
   │              wait for all four
   │                    │
   │   any CHANGES      │       all PASS
   └──── rounds left ───┤──────────────┐
                        │              ▼
              no rounds │         ┌──────────┐
                   left │         │ approver │ ──► decision.md
                        │         └────┬─────┘
                        │     ESCALATE │ APPROVE
                        ▼              │    │
                   needs-human ◄───────┘    ▼
                                          ready
```

### After the job is ready
```
  ready ──► open_pr.py: commit, push, open PR  (GitHub origin only)
                │
                ▼
     dashboard, while running, checks CI every 30s (ci.py)
                │
        ┌───────┴─────────┐
      passes             fails (GitHub Actions log readable)
        │                 │
        ▼                 ▼
    you merge      headless `claude -p "/factory rework"` ──► builder ──► reviews
                   (after 2 automatic fixes ──► needs-human)

  needs-human ──► you: Approve ──► ready
                       Request changes ──► rework
                       Hold / Reject
```

## Related tasks (tracks)
Unrelated tasks each get a worktree, a branch and a PR. To keep related ones together, indent them under
a parent in `factory/backlog.md`:
```
- [ ] [app] Checkout
  - [ ] add cart page
  - [ ] add payment form
- [ ] [app] fix login typo
```
`/factory next` runs the subtasks one at a time on `factory/checkout`. Each has its own spec and reviews,
and is committed there when ready. A GitHub project pushes it straight away, so finished work isn't only on
your machine: the first subtask opens a draft PR for the parent, later ones are added to it, and it is
marked ready for review after the last. Don't merge it before then.
A subtask that needs a human holds its track; other items carry on. If you reject one, run the dashboard's
cleanup command to set its changes aside. Put work added after the merge under a new parent.

## Layout
```
.claude/ (agents, skill)
factory/
  policy.md               git policy + scope rule (shared by all projects)
  projects.json           registry: name -> { path, github owner/repo, base_branch }
  projects/<project>.md   per-project facts: stack, verified commands, conventions, review focus
  config.json  backlog.md  jobs/<id>/job.json  dashboard.html
  track.py                backlog intake, and the shared branch for a parent's subtasks
  claim-id.sh  ids/<nnn>  claims job numbers, so parallel sessions never share one
  worktrees/<id>/         (gitignored) a checkout of the project repo on branch factory/<id>
~/projects/<project>/     your repos, wherever they are; only referenced by absolute path
```

## Use
Open Claude Code in this repo. For each project, once:
```
/factory init <project> /absolute/path/to/repo
```
`repo-scout` reads that repo, registers it in `factory/projects.json` and fills in
`factory/projects/<project>.md`. Review what it wrote. Then run `/factory <project> <feature>`, or add
`- [ ] [<project>] <feature>` lines to `factory/backlog.md` and run `/factory next`.

Jobs from different projects can run in parallel sessions. Job ids are global; the branch is `factory/<id>`
in the project's repo. If the project's `origin` is on GitHub, a ready job is committed, pushed and opened as a PR automatically
(`factory/open_pr.py`, needs a signed-in `gh` with `pr create --attach`); otherwise the engineer does it. The engineer merges.
Agents never edit `.github/`; each project keeps its own CI.

For UI changes the builder screenshots the affected pages (`factory/screenshot.py`, needs Chrome). They show on the
dashboard and are attached to the PR.

Dashboard: `python3 factory/dashboard.py [port]`, open http://localhost:8765/dashboard.html
(filter by project in the header). Cards waiting for a human have Approve, Request changes, Hold and Reject.
Request changes starts a headless Claude Code run (`claude -p`, auto permission mode) of `/factory rework`;
its final report is in `factory/jobs/<id>/rework-run.log`.
While it runs, the dashboard also checks CI on each open PR. A failed GitHub Actions run starts a rework from the
failed logs, at most `max_ci_fixes` times in a row (`config.json`). Other CI services only show pass or fail.

## The orchestrator (being built)
A program that takes work from `factory/queue.md` and runs each job by itself, replacing `/factory next`
([spec](.scratch/orchestrator/spec.md), [tickets](.scratch/orchestrator-build/issues/)). It runs real agents in
Docker Sandboxes. Its agents no longer work with `/factory` on this
branch; use `main` for that.

It needs Python 3.11 or later; the one that comes with macOS is older:
```sh
brew install python@3.12
sbx policy init deny-all     # once: sandboxes reach nothing unless a rule says so
claude setup-token           # once: then save the token it prints, which the orchestrator never sees
sbx secret set-custom -g --host api.anthropic.com --env CLAUDE_CODE_OAUTH_TOKEN --value-stdin
python3.12 factory/orchestrator start          # real agents, on your subscription
python3.12 factory/orchestrator start --fake   # or fakes: commits a made-up file to a factory/ branch of the project
python3.12 factory/orchestrator status
python3.12 factory/orchestrator stop
python3.12 factory/orchestrator init <project> [path]   # set a project up (or `/factory init`)
python3.12 -m unittest discover -s factory/orchestrator/tests
```
### Images and templates
A project says what it needs and may reach in `factory/projects/<project>.toml` (copy `_template.toml`). From
it the orchestrator builds a shared base image and, on top, that project's template, using only the base
branch's `Gemfile`, `Gemfile.lock` and `.ruby-version`. A template is rebuilt when the setup commands, setup
hosts or those files change. A failed build holds only that project; the dashboard shows why and the log.

To try a declaration out, build its template by hand:
```sh
python3.12 factory/orchestrator build <project>
FACTORY_REAL_SANDBOX=/path/to/rails/app python3.12 factory/orchestrator/tests/test_real_sandbox.py -v
```
`init` has the repo scout, in a sandbox, propose the project's `.toml` and `.md`. You approve the `.toml` and
what CI exposes to `factory/` branches on the dashboard; the commands are then verified. Jobs use exactly what
you approved: after a `.toml` change new ones wait, and after a CI workflow change they stop before pushing.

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

### Notifications and keep-awake
A Mac notification says when a job needs you, when it is `ready` (for a pull request, once CI passes or there is
none; a cancelled CI run says nothing), when a project's template fails to build, when a base branch turns red, and
when the whole factory is stuck: a sign-in that stopped working, work it can't take, or 3 crashes. Allow
notifications for Script Editor in System Settings if none appear. While a job is running, a plugged-in Mac is kept
awake (`caffeinate`); on battery it sleeps as usual. `start --fake` does neither.

### Tracks
Subtasks indented under a parent (`- [ ] [app] Checkout`, then `  - [ ] add cart page`) make a track, written
`→ track checkout` on the parent. They run one at a time, each on top of the last, on one branch and pull request.
A track waits while one of its jobs needs you. CI is followed on the newest subtask, against what is red on the base
branch. Request changes on an earlier one adds its fix on top. If you merge before they are all done, the rest go
on from the base branch into a new pull request (`factory/checkout-2`). If you close it unmerged, or add subtasks
after everything is done and merged, they wait: put them under a new parent.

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
Request changes starts the count again. Merging or closing the pull request stops any rework.

Checks already failing on the base are left alone, and named in the pull request and on the dashboard, which also
marks a project whose base branch is red. A merge conflict is only shown; Request changes brings the job onto the
latest base, and pushes the result as a merge commit.

An answered job waits for a slot, ahead of new queue lines, and carries on from where it stopped. Your notes are in
its `rework.md`, which the agents read. The old `factory/dashboard.py` uses the same port, so don't run both.

Whatever comes out of a sandbox is checked in code (`factory/orchestrator/guards.py`):
- A change to CI config is never pushed. The job stops after the build, and you can only Request changes or Reject.
- A change with paths or symlinks leading out of the project, or to Git's submodule settings, is refused.
- Reviewers and the approver see the base branch's `CLAUDE.md` and `.claude/`. A change to them, or to a file they
  bring in, waits for you even if the approver approves.
- Patches, reports, screenshots and command output have size limits.

Each agent's full output is in `factory/jobs/<id>/logs/`, and what the builder captured in `screenshots/`.

It logs to `factory/orchestrator.log`.

### Restarts
Running jobs carry on after `stop`, a crash or a reboot (the orchestrator does not start at login). Only the step
that was cut off is done again; finished reviews are kept, and a half-finished build is saved and handed to a new
sandbox. The orchestrator restarts itself after a crash. After 3 crashes in 10 minutes it stays off, and `status`
says why. A step that crashes have cut off twice waits for you (Retry or Reject); `stop` and sleep don't count.

## Toward GitHub
Each `job.json` records `repo` and `source` (`local` now, `github` + issue number later), so intake can
become a second adapter beside `backlog.md`: `gh issue list --repo <owner/repo> --label factory` for each
registered project. The planned shape is reusable workflows in this repo and a ~10-line caller workflow in each
project repo, with a GitHub App for cross-repo access. The pipeline is a single entry point (not one workflow per stage).
