# 16: Remove the old factory code and update the docs

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The branch holds one way of running the factory, and the README describes it.

**Blocked by:** 10 (CI watching and rework); 11 (Tracks: subtasks on one branch and PR); 14 (Project setup and project approval)

**Status:** ready-for-agent

- [ ] Only init remains of the `/factory` skill
- [ ] The old `factory/dashboard.html` is replaced by the orchestrator's page, which ticket 03 put in `factory/orchestrator/dashboard/`
- [ ] The replaced scripts, job id claiming and worktrees are gone, with their behaviour kept in the orchestrator
- [ ] The README, policy, ignore rules and backlog notes describe the new flow
- [ ] The untracked `orchestrator/` and `docs/` folders are left alone
