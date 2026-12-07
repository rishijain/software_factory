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

## Review focus (reviewers read their own section; leave a section out if it doesn't apply)

**Review focus: security:** <authorization mechanism and where it must be called, auth, sensitive data
in this app, upload handling, security scanner command>

**Review focus: code:** <framework idioms, performance pitfalls to flag, test expectations>

**Review focus: UI:** <design system / CSS framework and version, deprecated classes to reject,
shared components and where they live, responsive rules. Write `none` for a backend-only repo>

**Review focus: UX:** <accessibility target, copy and tone, i18n rules, error-state conventions>

## Human-review triggers
Always escalate to a human when a job touches: <e.g. billing/payroll logic, permissions, PII, infra config>.

**Git policy (non-negotiable):**
- Each job lives in its own git worktree `factory/worktrees/<job-id>` on branch `factory/<job-id>`.
- Agents **never commit, push, merge, rebase or open PRs.** The builder stages its work with
  `git add -A` so reviewers can read it with `git -C <wt> diff --cached`.
- The engineer commits, pushes and opens the PR into the base branch (see `board.json` → `base_branch`).
  Nothing is ever merged into the main branch by the factory.
