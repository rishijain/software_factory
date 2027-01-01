# 17: Prove it on a throwaway repo

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** Real jobs run end to end on a throwaway GitHub repo, and the branch is ready for the engineer to merge.

**Blocked by:** 12 (Restart and recovery); 13 (Usage limits and spending caps); 15 (Mac notifications and keep-awake); 16 (Remove the old factory code and update the docs)

**Status:** ready-for-agent

- [ ] One real job goes from the queue to a PR with passing CI
- [ ] Three jobs run at once with long builds and browser tests; memory and Pro usage are recorded
- [ ] All tests pass, and the spec's untested assumptions each have a recorded result
- [ ] The engineer decides whether to merge to `main`
