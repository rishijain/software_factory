# 10: CI watching and rework

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The orchestrator watches a published job's CI and sends it back to be fixed when a check that was green on the base now fails.

**Blocked by:** 09 (Publish to GitHub)

**Status:** ready-for-agent

- [ ] The base result is read from the commit the job branched from, waiting if still running; only checks that pass there, or have no base result, are fixed
- [ ] Already-red checks are named in the PR text and dashboard and given to builder and reviewers; a red base marks the project
- [ ] At most `max_ci_fixes` automatic fixes, then `needs-human`; "not this change's fault" goes there without changing code
- [ ] Request changes on `ready` ignores the running CI result, pushes new commits without force, and restarts the fix count; merging the PR stops the rework
- [ ] A merge conflict is shown; Request changes sends the job back with the latest base
