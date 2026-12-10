# Factory policy (every factory agent reads this)

**Git policy (non-negotiable):**
- Each job lives in its own git worktree `factory/worktrees/<job-id>` on branch `factory/<project>/<job-id>`.
- Agents **never commit, push, merge, rebase or open PRs.** The builder stages its work with
  `git add -A` so reviewers can read it with `git -C <wt> diff --cached`.
- The engineer commits, pushes and opens the PR into the base branch (see `factory/config.json` → `base_branch`).
  Nothing is ever merged into the main branch by the factory.

**Project scope (non-negotiable):** this is a monorepo. A job belongs to one project and may only
change files under `projects/<project>/` in its worktree. Anything outside it (other projects,
`.github/`, root config, `factory/`) is out of scope: the builder must not touch it, `reviewer-code`
fails the review if the diff does, and the approver escalates. If the feature needs such a change,
say so in `build.md` for the engineer.
