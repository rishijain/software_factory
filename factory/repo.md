# Repo facts (every factory agent reads this first)

> TEMPLATE: fill this in for the project the factory is installed in.

**App:** <what the app is, stack and versions>

**Layout:** <main source directories>

**Front end:** <framework, conventions, accessibility needs>

**Tests:** <framework, how to run targeted tests, what to skip>

```sh
# <wt> is the job's worktree, e.g. factory/worktrees/003-rate-limiting
<test command for targeted paths>
<lint command for changed files>
```

**Conventions:** <style guide, small focused changes, reuse existing code, no secrets>

**Git policy (non-negotiable):**
- Each job lives in its own git worktree `factory/worktrees/<job-id>` on branch `factory/<job-id>`.
- Agents **never commit, push, merge, rebase or open PRs.** The builder stages its work with
  `git add -A` so reviewers can read it with `git -C <wt> diff --cached`.
- The engineer commits, pushes and opens the PR into the base branch (see `board.json` → `base_branch`).
  Nothing is ever merged into the main branch by the factory.
