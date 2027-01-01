# 06: Review rounds and the engineer's decisions

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A job with CHANGES goes back to the builder; one that cannot finish by itself waits in `needs-human`, and the engineer decides on the dashboard.

**Blocked by:** 03 (Dashboard served by the orchestrator)

**Status:** ready-for-agent

- [ ] The build and review loop, verdicts and approval rules behave as today's, up to `max_rounds`
- [ ] Approve, Request changes, Reject and Retry (optional note) are offered exactly as the spec's table says for each reason
- [ ] Request changes also works on `ready` jobs; Reject works on any unfinished job
- [ ] A Stop button stops a running job's step
- [ ] A job that stops running gives up its slot and sandboxes after its work, including half-finished changes, is saved out
