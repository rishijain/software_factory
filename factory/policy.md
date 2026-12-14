# Factory policy (every factory agent reads this)

**Git policy (non-negotiable):**
- Each job lives in its own git worktree `factory/worktrees/<job-id>`, created from the project's repo
  (path in `factory/projects.json`) on branch `factory/<job-id>`.
- Agents **never commit, push, merge, rebase or open PRs.** The builder stages its work with
  `git add -A` so reviewers can read it with `git -C <wt> diff --cached`.
- Once a job is `ready`, `factory/open_pr.py` (run by the orchestrator or the dashboard, not by an agent)
  commits, pushes and opens the PR into the project's `base_branch`, only if its `origin` is on GitHub.
  Otherwise the engineer commits and pushes.
- If a job already has commits (it was reworked after its PR), review the whole change:
  `git -C <wt> diff --cached --merge-base <base_branch>` (`origin/<base_branch>` for a GitHub project).
- Nothing is ever merged into the base branch by the factory. The engineer merges.

**Scope (non-negotiable):** a job belongs to one project, and its worktree is a checkout of that
project's own repo. Agents never touch `.github/` or other CI/deploy config, and never touch anything
outside their worktree and their own `factory/jobs/<id>/` folder. `reviewer-code` fails the review if
the diff touches CI config, and the approver escalates. If the feature needs such a change, say so in
`build.md` for the engineer.
