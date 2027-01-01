# 08: Full queue rules and three slots

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The engineer adds several lines and the orchestrator picks them up by the spec's rules, running up to `jobs_at_once` at a time.

**Blocked by:** 03 (Dashboard served by the orchestrator)

**Status:** resolved

- [x] Lines are taken once the file has been unchanged for 30 seconds, and become jobs only when a slot is free
- [x] Jobs waiting for a slot again come first, then queue lines top to bottom; a blocked line does not block those below
- [x] A duplicate of an unfinished job is skipped and reported; editing or deleting a taken line changes nothing
- [x] Unusable lines are left as they are and shown on the dashboard with the reason
- [x] A Pause switch stops new queue lines only and survives a restart
- [x] Nothing outside the source relies on `queue.md` existing

## Answer

Built 2027-01-01. Tested with fake agents and sandboxes, including `start --fake` and `stop` on a throwaway folder
and a screenshot of the paused dashboard. Not run with several real sandboxes at once.

- One dispatcher takes work; each job runs on its own thread in one of `jobs_at_once` slots.
- The orchestrator marking a line does not restart the 30 seconds.
- A `ready` job is unfinished, so its line can't be queued again until it is merged, closed or rejected.
- `stop` now ends every running job's agents and removes their sandboxes.
- A template rebuild keeps the older template while a running job still uses it.
- Fixed a hang from 07: a command in a sandbox that was slow to read its input never got all of it.

Left for later tickets:

- A template is still built by the dispatcher, so no new job starts until it is done. Running jobs carry on.
- **09:** without `merged` or Mark merged, a `ready` job stays unfinished.
- **11:** lines with subtasks are still reported as not built.
