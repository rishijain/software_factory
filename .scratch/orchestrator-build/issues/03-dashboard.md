# 03: Dashboard served by the orchestrator

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The engineer opens the dashboard on their Mac and sees every job, its state and why it is there, and the next steps after a job.

**Blocked by:** 02 (One queue line becomes a ready job, with fakes)

**Status:** ready-for-agent

- [ ] Served by the orchestrator on the configured port, reachable from this machine only, with no login
- [ ] Shows jobs, states, verdicts per round, reasons and next steps
- [ ] Sends requests to the orchestrator and edits no files
- [ ] Agent text is shown as text, never as HTML or script
