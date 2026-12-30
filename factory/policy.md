# Factory policy (every factory agent reads this)

**Git policy (non-negotiable):**
- Each job works in the git worktree and branch named in its `job.json` (`worktree`, `branch`), created
  from the project's repo (path in `factory/projects.json`): normally `factory/worktrees/<job-id>` on
  branch `factory/<job-id>`.
- A job with a `track` is one subtask of a parent task. The track's jobs share `factory/worktrees/<track>`
  and branch `factory/<track>`, one job at a time.
- Agents **never commit, push, merge, rebase or open PRs.** The builder stages its work with
  `git add -A` so reviewers can read it with `git -C <wt> diff --cached`.
- Once a job is `ready`, `factory/open_pr.py` (run by the orchestrator or the dashboard, not by an agent)
  commits, pushes and opens the PR into the project's `base_branch`, only if its `origin` is on GitHub.
  Otherwise the engineer commits and pushes.
- For a job with a `track`, `factory/open_pr.py` commits it to the track's branch when it is `ready`
  (even without GitHub). For a GitHub project it is pushed at once: the first subtask opens one draft
  pull request, later ones are added to it, and it is marked ready after the last. `diff --cached` is
  always just this job's new work. Earlier subtasks are committed and are not under review. After a
  rework, this job's earlier work is in the `commits` listed in its `job.json` (`git -C <wt> show <sha>`).
- If a job without a `track` already has commits (it was reworked after its PR), review the whole change:
  `git -C <wt> diff --cached --merge-base <base_branch>` (`origin/<base_branch>` for a GitHub project).
- Nothing is ever merged into the base branch by the factory. The engineer merges.

**Scope (non-negotiable):** a job belongs to one project, and its worktree is a checkout of that
project's own repo. Agents never touch `.github/` or other CI/deploy config, and never touch anything
outside their worktree and their own `factory/jobs/<id>/` folder. `reviewer-code` fails the review if
the diff touches CI config, and the approver escalates. If the feature needs such a change, say so in
`build.md` for the engineer.
