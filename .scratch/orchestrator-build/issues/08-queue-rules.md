# 08: Full queue rules and three slots

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The engineer adds several lines and the orchestrator picks them up by the spec's rules, running up to `jobs_at_once` at a time.

**Blocked by:** 03 (Dashboard served by the orchestrator)

**Status:** ready-for-agent

- [ ] Lines are taken once the file has been unchanged for 30 seconds, and become jobs only when a slot is free
- [ ] Jobs waiting for a slot again come first, then queue lines top to bottom; a blocked line does not block those below
- [ ] A duplicate of an unfinished job is skipped and reported; editing or deleting a taken line changes nothing
- [ ] Unusable lines are left as they are and shown on the dashboard with the reason
- [ ] A Pause switch stops new queue lines only and survives a restart
- [ ] Nothing outside the source relies on `queue.md` existing
