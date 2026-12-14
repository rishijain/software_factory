# Factory policy (every factory agent reads this)

**Git policy (non-negotiable):**
- Each job lives in its own git worktree `factory/worktrees/<job-id>`, created from the project's repo
  (path in `factory/projects.json`) on branch `factory/<job-id>`.
- Agents **never commit, push, merge, rebase or open PRs.** The builder stages its work with
  `git add -A` so reviewers can read it with `git -C <wt> diff --cached`.
- The engineer commits, pushes and opens the PR into the base branch (the project's `base_branch` in `factory/projects.json`).
  Nothing is ever merged into the base branch by the factory.

**Scope (non-negotiable):** a job belongs to one project, and its worktree is a checkout of that
project's own repo. Agents never touch `.github/` or other CI/deploy config, and never touch anything
outside their worktree and their own `factory/jobs/<id>/` folder. `reviewer-code` fails the review if
the diff touches CI config, and the approver escalates. If the feature needs such a change, say so in
`build.md` for the engineer.
