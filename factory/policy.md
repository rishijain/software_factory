# Factory policy (every factory agent reads this)

**Git policy (non-negotiable):**
- Each job works on a private clone of one project inside a sandbox, checked out at the job's base commit.
- Agents **never commit, push, merge, rebase or open PRs.** The builder stages its work with `git add -A`.
  Only what is staged leaves the sandbox; reviewers and the approver read it with `git diff --cached`.
- The factory itself commits and publishes a job once it is approved. Nothing is ever merged into the base
  branch by the factory. The engineer merges.

**Scope (non-negotiable):** a job belongs to one project. Agents never touch `.github/` or other CI/deploy
config. `reviewer-code` fails the review if the diff touches CI config, and the approver escalates. If the
feature needs such a change, the builder says so in its report for the engineer.

**Real keys (non-negotiable):** sandboxes hold only made-up values. A test that needs a real key or secret is
skipped, never faked into passing, and listed as not run.
