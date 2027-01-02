# 12: Restart and recovery

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The orchestrator survives crashes, sleep and `stop` without losing work or redoing finished steps.

**Blocked by:** 05 (A job runs in real sandboxes with real agents); 06 (Review rounds and the engineer's decisions)

**Status:** resolved

- [x] It restarts itself after a crash; after 3 crashes in 10 minutes it stays off and says why
- [x] Only the interrupted step is redone and finished reviews are kept
- [x] A step interrupted twice counts as failed; interruptions by `stop` or sleep don't count
- [x] Half-finished changes are saved and a new sandbox carries on from them

## Answer

Built 2027-01-01. Tested with fake agents and sandboxes, including killing the real orchestrator processes. Saving
work from a left-over sandbox and removing it was also checked once against real `sbx`, with no agent. Not tried
with a real agent or a real sleep (ticket 17).

- `run` now supervises a `work` process and restarts it. Giving up is shown by `status` and in the log; the Mac
  notification is ticket 15.
- A crash is an orchestrator that ended without being asked, a reboot without a clean shutdown included.
- Sleep is told from the wall clock running ahead of the monotonic one by more than 30 seconds during a step.
- Stop and Reject chosen on a running job are now kept if the orchestrator ends before acting on them.
