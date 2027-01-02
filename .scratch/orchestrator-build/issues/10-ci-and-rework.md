# 10: CI watching and rework

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The orchestrator watches a published job's CI and sends it back to be fixed when a check that was green on the base now fails.

**Blocked by:** 09 (Publish to GitHub)

**Status:** resolved

- [x] The base result is read from the commit the job branched from, waiting if still running; only checks that pass there, or have no base result, are fixed
- [x] Already-red checks are named in the PR text and dashboard and given to builder and reviewers; a red base marks the project
- [x] At most `max_ci_fixes` automatic fixes, then `needs-human`; "not this change's fault" goes there without changing code
- [x] Request changes on `ready` ignores the running CI result, pushes new commits without force, and restarts the fix count; merging the PR stops the rework
- [x] A merge conflict is shown; Request changes sends the job back with the latest base

## Answer

Built 2027-01-01. Tested with a fake GitHub. Against the real one, only reading a commit's checks and a pull
request's mergeable state has been tried (on a public repo); reading failed logs, commenting and a real rework are
untried until ticket 17.

Choices made where the spec said nothing:

- A pushed commit with no checks, or only passing ones, counts as running for 2 minutes, as GitHub lists checks late.
- Automatic fixes are counted until Request changes; a green run in between does not reset the count.
- A failing check with no GitHub Actions log to read goes to `needs-human`, as does a fix that changes nothing.
- Approving a `ci-failing` or `not-this-change` job accepts that commit's failure: it is not fixed again.
- Cancelled or skipped base checks count as no base result.
- A red base found after the pull request was opened is added to it as a comment.
- A base branch's checks are re-read every 5 minutes while it is red or has unfinished jobs.
- A conflicting job is moved to the latest base with conflict markers for the builder, and pushed as a merge commit.

Left for later tickets:

- **15:** nothing is notified yet: `ready` after CI, red base and merge conflict are only shown and logged.
- A base commit with a check that never finishes keeps a failing job at "waiting for the base commit's CI".
