# 06: Review rounds and the engineer's decisions

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A job with CHANGES goes back to the builder; one that cannot finish by itself waits in `needs-human`, and the engineer decides on the dashboard.

**Blocked by:** 03 (Dashboard served by the orchestrator)

**Status:** resolved

- [x] The build and review loop, verdicts and approval rules behave as today's, up to `max_rounds`
- [x] Approve, Request changes, Reject and Retry (optional note) are offered exactly as the spec's table says for each reason
- [x] Request changes also works on `ready` jobs; Reject works on any unfinished job
- [x] A Stop button stops a running job's step
- [x] A job that stops running gives up its slot and sandboxes after its work, including half-finished changes, is saved out

## Answer

Built 2027-01-01. Tested with fake agents and sandboxes and with the stand-in for `sbx`; not run with real agents or
in a real sandbox, and the dashboard's buttons were not tried in a browser.

- A decision puts the job back to `queued`. `job.json` records `next` (the step to carry on from) and `reason`
  (why it waits), which picks the choices.
- A retry redoes only the step that failed. Finished reviews are kept.
- The choices for CI config, CI failing and base `CLAUDE.md` changes are in the table; 07 and 10 set those reasons.

Left for later tickets:

- **12:** `stop` (the command) still doesn't save a builder's unfinished work, unlike the Stop button.
- **13:** a run that hits its spending cap is retried once and reported as a failed step.
