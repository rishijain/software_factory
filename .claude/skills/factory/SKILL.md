---
name: factory
description: Run the software factory on a monorepo. A feature for one project goes through spec, build, four parallel reviews and an approver, with each job's state in factory/jobs/<id>/job.json. Use only when the user types /factory.
argument-hint: "init <project> | <project> <feature> | next | approve <job-id> | rework <job-id> <note>"
disable-model-invocation: true
---
# /factory: you are the orchestrator

You run the loop below, spawn every agent, and you are the **only writer of `job.json` for your jobs**.
Other sessions may be running other jobs at the same time, in the same project or not. That is normal:
don't stop or wait for them.
This is a monorepo: each project's code is in `projects/<project>/` and its facts are in
`factory/projects/<project>.md`. Every job belongs to exactly one project.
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
| `ready`      | nobody: the engineer commits, pushes, opens the PR        |                                          |

All paths below are relative to the repo root. Read `factory/policy.md` once: it holds the git
policy (agents never commit, push or merge) and the project-scope rule (a job only touches
`projects/<project>/`).

## Job state

Each job has its own `factory/jobs/<id>/job.json`. There is no shared board file.

```json
{ "id": "003-rate-limiting", "project": "app-a", "title": "Rate limiting", "feature": "<full request text>",
  "branch": "factory/app-a/003-rate-limiting", "worktree": "factory/worktrees/003-rate-limiting",
  "builder": "builder-003-rate-limiting", "stage": "review", "round": 2, "round_limit": 2,
  "reviews": { "security": "CHANGES", "ux": "PASS", "ui": "pending", "code": "PASS" },
  "history": [ { "security": "CHANGES", "ux": "CHANGES", "ui": "PASS", "code": "PASS" } ],
  "decision": null, "note": "", "created": "<iso>", "updated": "<iso>" }
```

`reviews` is the current round; `history[i]` holds the verdicts of round `i+1` once that round is
over. Review values are `pending`, `PASS` or `CHANGES`. `note` is a one-line human-readable status
(why it needs a human, what the engineer does next). Rewrite your job's file on every change, keep it
valid JSON, and set `updated`. The dashboard polls it, so update it the moment anything happens.
`base_branch` and `max_rounds` are in `factory/config.json`.

**Other sessions' jobs.** Only touch a job that you created, or that the user names in `approve`,
`rework` or an explicit request to take it over.

## Commands

### `/factory init <project>`
One-time setup for one project, or again to refresh it. Run it once per project.
1. **Check.** `projects/<project>/`, `factory/projects/_template.md`, `factory/policy.md`,
   `factory/config.json` and `.claude/agents/` must exist. If not, say what is missing and stop.
2. **Scout.** Spawn `repo-scout`: "Repo root `<cwd>`, project `<project>`. Write
   `factory/projects/<project>.md`." It returns the detected base branch and a list of unknowns.
3. **Wire up.** Set `base_branch` in `factory/config.json` to the branch the scout reported (keep the
   rest of the file). Ensure `.gitignore` contains the line `factory/worktrees/` (append it if missing,
   create the file if needed).
4. **Confirm.** Show the user the new `factory/projects/<project>.md` and the scout's unknowns. Ask
   them to correct anything wrong. Apply their corrections yourself, since this is a small text edit
   and not agent work. Do not commit.
5. **Report** in 2-3 lines: what was filled in, what still needs the engineer, and that
   `/factory <project> <feature>` is ready to use.

### `/factory <project> <feature>`: new job
0. The first word is the project. It must have `factory/projects/<project>.md` (and no `TEMPLATE:` line in
   it) and a folder `projects/<project>/`. If the file is missing, list the projects that have one and stop.
   If it still contains `TEMPLATE:`, tell the user to run `/factory init <project>` and stop.
1. **Create.** The id is the next 3-digit number after the highest folder in `factory/jobs/`, plus a
   2-4 word kebab slug (`004-csv-export`). Job ids are numbered across all projects. Claim it with
   `mkdir factory/jobs/<id>` (no `-p`). If that fails, or another folder now has the same number,
   remove the folder you made (if any) and try the next number. Then create the worktree:
   `git worktree add -b factory/<project>/<id> factory/worktrees/<id> <base_branch>`.
   Write the job's `job.json`: `project`, `branch: "factory/<project>/<id>"`, `stage: "spec"`, `round: 0`, `round_limit: max_rounds`, all reviews `pending`.
2. **Spec.** Spawn `spec-writer`: "Job `<id>`, project `<project>`. Write `factory/jobs/<id>/spec.md`." When it returns,
   check that spec.md exists (if not, set `needs-human` with a note and stop).
3. **Build.** Set `stage: "build"`, `round: 1`. Spawn `builder` with the name `builder-<id>`
   (if your Agent tool has no name field, put `builder-<id>` in the description and store the
   returned agent id in the job's `builder` field). Prompt: "Job `<id>`, project `<project>`, round 1.
   Worktree `factory/worktrees/<id>`." When it returns, check that `build.md` has a `## Round 1` section.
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
8. **Report** in 3-5 lines: the stage, the verdicts per round, and for `ready` the engineer hand-off:
   ```sh
   git -C factory/worktrees/<id> commit -m "<commit message from decision.md>"
   git -C factory/worktrees/<id> push -u origin factory/<project>/<id>   # then open a PR into <base_branch>
   git worktree remove factory/worktrees/<id>                    # after the PR merges
   ```

### `/factory next`
Take the first `- [ ] [<project>] <feature>` line in `factory/backlog.md` and run it as
`/factory <project> <feature>`. As soon as the id is claimed, mark the line `- [x] … → <id>`, editing
only that line (never rewrite the file). If another session marked it first, remove your empty job
folder and take the next line. A line without a `[<project>]` prefix is skipped, with a
note to the user. If no usable unchecked line remains, say so.

### `/factory approve <job-id>`
Only for a job in `needs-human`. Set `stage: "ready"`, `decision: "APPROVE (human)"`, note
"approved by human", and print the hand-off from step 8. You do not commit or merge: the engineer does.

### `/factory rework <job-id> <note>`
For a job in `needs-human` or `ready`. Append the note under a dated `## <date>` heading in
`factory/jobs/<id>/rework.md`. Move `reviews` into `history`, `round += 1`,
`round_limit = round + max_rounds - 1`, `stage: "build"`, `decision: null`. Resume or respawn
`builder-<id>`: "Round `<n>`, project `<project>`. Read `factory/jobs/<id>/rework.md` and the reviews in
`factory/jobs/<id>/round-<n-1>/`. Append `## Round <n>` to build.md." Then continue at step 4.

## Dashboard
`cd factory && python3 -m http.server 8765`, then open http://localhost:8765/dashboard.html.
Tell the user this the first time you run in a session.
