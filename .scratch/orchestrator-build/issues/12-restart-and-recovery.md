# 12: Restart and recovery

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The orchestrator survives crashes, sleep and `stop` without losing work or redoing finished steps.

**Blocked by:** 05 (A job runs in real sandboxes with real agents); 06 (Review rounds and the engineer's decisions)

**Status:** ready-for-agent

- [ ] It restarts itself after a crash; after 3 crashes in 10 minutes it stays off and says why
- [ ] Only the interrupted step is redone and finished reviews are kept
- [ ] A step interrupted twice counts as failed; interruptions by `stop` or sleep don't count
- [ ] Half-finished changes are saved and a new sandbox carries on from them
