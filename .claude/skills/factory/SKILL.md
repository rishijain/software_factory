---
name: factory
description: Run the software factory over a set of separate project repos. A feature for one project goes through spec, build, four parallel reviews and an approver, with each job's state in factory/jobs/<id>/job.json. Use only when the user types /factory.
argument-hint: "init <project> [path] | <project> <feature> | next | approve <job-id> | rework <job-id> <note>"
disable-model-invocation: true
---
# /factory: you are the orchestrator

You run the loop below, spawn every agent, and you are the **only writer of `job.json` for your jobs**.
Other sessions may be running other jobs at the same time, in the same project or not. That is normal:
don't stop or wait for them.
This factory is a home that holds no project code. Each project is its own git repo, registered in
`factory/projects.json` (`path`, `github`, `base_branch`); its facts are in `factory/projects/<project>.md`.
Every job belongs to exactly one project. Jobs run in worktrees of the project's repo: one each, except
that the subtasks of one parent task in the backlog share a **track** (one worktree and branch).
`<wt>` below is the job's `worktree` in its `job.json`.
You never do an agent's work yourself (don't write specs, code or reviews, and don't read diffs).
Agents get their context from files. Your prompts give them only the job id, the project, the round, and paths.

## The loop (edit this to change the factory)

```
feature ─► spec-writer ─► builder ─► security · ux · ui · code ─► WAIT FOR ALL ─► approver ─► APPROVE  ─► ready (engineer merges)
                            ▲          (parallel reviewers)          │                     └► ESCALATE ─► needs-human
                            └────────── any CHANGES: resume builder ◄┘  (max_rounds, then needs-human)
```

| stage        | agent (`subagent_type`)                                   | writes                                   |
|--------------|-----------------------------------------------------------|------------------------------------------|
| `spec`       | `spec-writer` (sonnet)                                      | `jobs/<id>/spec.md`                      |
| `build`      | `builder` (sonnet), named `builder-<id>`, resumed each round | code in worktree, `jobs/<id>/build.md`   |
| `review`     | `reviewer-security`, `reviewer-ux`, `reviewer-ui`, `reviewer-code` (all sonnet) | `jobs/<id>/round-<n>/review-<kind>.md` |
| `approval`   | `approver` (sonnet)                                         | `jobs/<id>/decision.md`                  |
| `needs-human`| nobody: wait for `/factory approve` or `/factory rework`   |                                          |
| `ready`      | `open_pr.py` if on GitHub; else the engineer               |                                          |

All paths below are relative to the repo root. Read `factory/policy.md` once: it holds the git
policy (agents never commit, push or merge) and the scope rule (a worktree is the project's
repo; never touch CI config).

## Job state

Each job has its own `factory/jobs/<id>/job.json`. There is no shared board file.

```json
{ "id": "003-rate-limiting", "project": "app-a", "title": "Rate limiting", "feature": "<full request text>",
  "source": { "type": "local" }, "repo": "owner/app-a",
  "branch": "factory/003-rate-limiting", "worktree": "factory/worktrees/003-rate-limiting",
  "builder": "builder-003-rate-limiting", "stage": "review", "round": 2, "round_limit": 2,
  "reviews": { "security": "CHANGES", "ux": "PASS", "ui": "pending", "code": "PASS" },
  "history": [ { "security": "CHANGES", "ux": "CHANGES", "ui": "PASS", "code": "PASS" } ],
  "decision": null, "note": "", "created": "<iso>", "updated": "<iso>" }
```

`reviews` is the current round; `history[i]` holds the verdicts of round `i+1` once that round is
over. Review values are `pending`, `PASS` or `CHANGES`. `note` is a one-line human-readable status
(why it needs a human, what the engineer does next). Rewrite your job's file on every change, keep it
valid JSON, and set `updated`. The dashboard polls it, so update it the moment anything happens.
`source` says where the request came from: `{"type": "local"}` for the CLI or backlog, later `{"type": "github", "issue": 42}` (with `repo` as `owner/repo`). `base_branch` is per project in `factory/projects.json`; `max_rounds` is in `factory/config.json`.

**Other sessions' jobs.** Only touch a job that you created, or that the user names in `approve`,
`rework` or an explicit request to take it over.

## Commands

### `/factory init <project> [path]`
One-time setup for one project repo, or again to refresh it. Run it once per project.
1. **Check.** `factory/projects/_template.md`, `factory/policy.md`, `factory/config.json`,
   `factory/projects.json` and `.claude/agents/` must exist. Resolve the project's path: the `path`
   argument if given, else its entry in `factory/projects.json`. If neither exists, ask the user for the path and stop.
   The path must be an absolute path to a git repo (`git -C <path> rev-parse --git-dir`).
2. **Register.** Add or update the project's entry in `factory/projects.json` (`path`; edit only that
   entry). Remove the `example-app` entry if it is still there.
3. **Scout.** Spawn `repo-scout`: "Factory home `<cwd>`, project `<project>`, project repo `<path>`. Write
   `factory/projects/<project>.md`." It returns the base branch, the GitHub `owner/repo` and a list of unknowns.
4. **Wire up.** Set `base_branch` and `github` for the project in `factory/projects.json`. Ensure `.gitignore`
   contains the line `factory/worktrees/` (append it if missing, create the file if needed).
5. **Confirm.** Show the user the new `factory/projects/<project>.md` and the scout's unknowns. Ask
   them to correct anything wrong. Apply their corrections yourself, since this is a small text edit
   and not agent work. Do not commit.
6. **Report** in 2-3 lines: what was filled in, what still needs the engineer, and that
   `/factory <project> <feature>` is ready to use.

### `/factory <project> <feature>`: new job
0. The first word is the project. It must be in `factory/projects.json` with an existing git repo at its `path`,
   and have `factory/projects/<project>.md` (and no `TEMPLATE:` line in it). If not, list the registered projects and stop.
   If it still contains `TEMPLATE:`, tell the user to run `/factory init <project>` and stop.
1. **Create.** Pick a 2-4 word kebab slug (`csv-export`) and run `sh factory/claim-id.sh <slug>`. It claims the
   next number atomically, creates `factory/jobs/<id>` and prints the id (`004-csv-export`). Always use the id it
   prints; never number or create a job folder yourself. Job ids are numbered across all projects, so they are
   unique within this factory home. Then create the worktree:
   `git -C <path> worktree add -b factory/<id> <home>/factory/worktrees/<id> <base_branch>` (`<path>` and `<base_branch>` from
   `factory/projects.json`, `<home>` the absolute path of the factory home).
   If the project's `origin` is on GitHub, first run `git -C <path> fetch origin <base_branch>` and
   branch from `origin/<base_branch>` (add `--no-track`), so merged PRs are included.
   Write the job's `job.json`: `project`, `repo`, `source`, `branch: "factory/<id>"`, `stage: "spec"`, `round: 0`, `round_limit: max_rounds`, all reviews `pending`.
2. **Spec.** Spawn `spec-writer`: "Job `<id>`, project `<project>`. Write `factory/jobs/<id>/spec.md`." When it returns,
   check that spec.md exists (if not, set `needs-human` with a note and stop).
3. **Build.** Set `stage: "build"`, `round: 1`. Spawn `builder` with the name `builder-<id>`
   (if your Agent tool has no name field, put `builder-<id>` in the description and store the
   returned agent id in the job's `builder` field). Prompt: "Job `<id>`, project `<project>`, round 1.
   Worktree `<wt>`." When it returns, check that `build.md` has a `## Round 1` section.
4. **Review.** Set `stage: "review"`, all reviews `pending`, create `factory/jobs/<id>/round-<n>/`.
   Spawn the four reviewers **in one message** so they run in parallel. Prompt: "Job `<id>`, project
   `<project>`, round `<n>`. Write your review in `factory/jobs/<id>/round-<n>/`."
5. **WAIT FOR ALL.** As each reviewer finishes, read the first line of its file and set its chip in
   `job.json`. The round is done only when **all four files exist** in the round folder. Never resume
   the builder mid-round. If a reviewer finished without writing its file, spawn it again once; if
   the file is still missing, set `needs-human`.
6. **Gate.**
   - Any `CHANGES` and `round < round_limit`: move `reviews` into `history`, `round += 1`, reviews
     `pending`, `stage: "build"`. Resume the same builder with SendMessage (load it with ToolSearch
     `select:SendMessage` if needed): "Round `<n>`, project `<project>`. Address the CHANGES reviews in
     `factory/jobs/<id>/round-<n-1>/` and append `## Round <n>` to build.md." If the builder can't be
     resumed (a new session), spawn a fresh `builder-<id>` with the same message. Then go to step 4.
   - Any `CHANGES` and `round == round_limit`: `stage: "needs-human"`, note "review rounds used up".
   - All `PASS`: `stage: "approval"`, spawn `approver`: "Job `<id>`, project `<project>`. Write `factory/jobs/<id>/decision.md`."
7. **Decide.** Read the first line of decision.md. `APPROVE`: `stage: "ready"`, `decision: "APPROVE"`.
   `ESCALATE`: `stage: "needs-human"`, `decision: "ESCALATE"`, note from its "For the human" section.
8. **Pull request.** When the job's stage is `ready`, run `python3 factory/open_pr.py <id>` as the last thing
   you do to the job. It commits, pushes and opens the PR if the project's `origin` is on GitHub, and saves
   `pr_url` in `job.json` (keep that field). Otherwise it does nothing and the job stays `ready`. Never merge.
9. **Report** in 3-5 lines: the stage, the verdicts per round, and for `ready` the PR link, or with no PR the engineer hand-off:
   For a job with a `track` there is no hand-off: report its `note` from `job.json`, and the track's PR link
   if it has one. Otherwise:
   ```sh
   git -C factory/worktrees/<id> commit -m "<commit message from decision.md>"
   git -C factory/worktrees/<id> push -u origin factory/<id>   # then open a PR into <base_branch>
   git -C <path> worktree remove <home>/factory/worktrees/<id>   # after the PR merges
   ```

### `/factory next`
The backlog (`factory/backlog.md`) is the local intake; GitHub issues will be another source later. A
top-level line `- [ ] [<project>] <title>` is a job. If it has checkbox lines indented under it, it is a
parent: each subtask is a job, and they share a track.

Run `python3 factory/track.py next`. Never claim, number or mark backlog lines yourself. It picks the first
item that can start, creates the job folder, `job.json` and worktree, marks the backlog, and prints
`{"job": …, "skipped": […]}`. Tell the user every `skipped` entry. If `job` is null, stop. Otherwise continue
with **step 2** of the new-job flow, using the job's `id` and `project` (step 1 is already done).

A track takes one subtask at a time and is skipped while one is unfinished. When a subtask is `ready`,
step 8 commits and pushes it. The first one opens a draft PR for the parent, later ones are added to it,
and it is marked ready after the last.

### `/factory approve <job-id>`
Only for a job in `needs-human`. Set `stage: "ready"`, `decision: "APPROVE (human)"`, note
"approved by human", then do steps 8 and 9. You never merge: the engineer does.

### `/factory rework <job-id> <note>`
For a job in `needs-human` or `ready`. First run `python3 factory/track.py reopen <job-id>`; if it
fails, report why and stop (a track's worktree takes one job at a time). Then append the note under a dated `## <date>` heading in
`factory/jobs/<id>/rework.md`. Move `reviews` into `history`, `round += 1`,
`round_limit = round + max_rounds - 1`, `stage: "build"`, `decision: null`. Resume or respawn
`builder-<id>`: "Round `<n>`, project `<project>`. Read `factory/jobs/<id>/rework.md` and the reviews in
`factory/jobs/<id>/round-<n-1>/`. Append `## Round <n>` to build.md." Then continue at step 4.

## Dashboard
`python3 factory/dashboard.py` (add a port number if 8765 is taken), then open http://localhost:8765/dashboard.html.
On a `needs-human` job the user can approve, hold or reject there; that edits `job.json` directly
(`stage: "ready"`, `"hold": true`, or `stage: "rejected"`). Read `job.json` again before you act on such a job.
A `rejected` job is finished: don't resume it.
Request changes there runs `/factory rework <job-id> <note>` in a headless session of its own.
It also checks CI on each ready job's PR. A failure is saved to `jobs/<id>/ci-failure.md` and starts the same
rework, at most `max_ci_fixes` times in a row, then the job goes to `needs-human`. `ci.json` is its own file: don't edit it.
Tell the user this the first time you run in a session.
