# 16: Remove the old factory code and update the docs

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The branch holds one way of running the factory, and the README describes it.

**Blocked by:** 10 (CI watching and rework); 11 (Tracks: subtasks on one branch and PR); 14 (Project setup and project approval)

**Status:** resolved

- [x] Only init remains of the `/factory` skill
- [x] The old `factory/dashboard.html` is replaced by the orchestrator's page, which ticket 03 put in `factory/orchestrator/dashboard/`
- [x] The replaced scripts, job id claiming and worktrees are gone, with their behaviour kept in the orchestrator
- [x] The README, policy, ignore rules and backlog notes describe the new flow
- [x] The untracked `orchestrator/` and `docs/` folders are left alone

## Answer

Built 2027-01-01. Removed `track.py`, `open_pr.py`, `ci.py`, `dashboard.py`, `dashboard.html`, `screenshot.py` and
`claim-id.sh`. `factory/policy.md` already described the new flow. The `orchestrator/` and `docs/` folders are
not in this checkout.

Comparing the old scripts with the orchestrator found two behaviours it had not kept, now added:
- CI passing resets the count of automatic fixes, which along a track was otherwise never reset.
- The dashboard shows a job's screenshots. Looked at once in headless Chrome with made-up data.

Not carried over from the old dashboard: the project filter, the summary counts, rendered markdown and the CI
state as its own label on a card (a ready job's note says it). Hold and the backlog column are gone by design.
