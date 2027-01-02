# 17: Prove it on a throwaway repo

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** Real jobs run end to end on a throwaway GitHub repo, and the branch is ready for the engineer to merge.

**Blocked by:** 12 (Restart and recovery); 13 (Usage limits and spending caps); 15 (Mac notifications and keep-awake); 16 (Remove the old factory code and update the docs)

**Status:** ready-for-agent

- [ ] One real job goes from the queue to a PR with passing CI
- [ ] Three jobs run at once with long builds and browser tests; memory and Pro usage are recorded
- [ ] All tests pass, and the spec's untested assumptions each have a recorded result
- [ ] The engineer decides whether to merge to `main`

## Progress (2027-01-01)

Throwaway repo: `rishijain/factory-proof` (private; Rails 8.1, Postgres, system tests; CI green on `main`). The app and
a separate factory home are in `~/rishi/projects/throwaway/factory-proof/{app,home}`; pass `--home` to every command.

- All 212 tests pass (1 skipped: the real-sandbox test).
- Found and fixed: every job on a GitHub project would have failed, as `origin` inside a sandbox is the GitHub URL.
- Found and fixed: the repo scout was not told what the base image provides, and guessed a wrong apt host and
  database URL. The corrected prompt has not been tried with a new scout run.
- `init` ran for real. Waiting for the engineer to approve the project on the dashboard; one job is queued.
