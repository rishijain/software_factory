# 02: One queue line becomes a ready job, with fakes

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The engineer adds one line to the queue and runs `start`. The orchestrator, in the background, turns it into a job and drives it through spec, build, the four reviews and approval to `ready`, committed on a `factory/` branch of a project without GitHub. A fake agent and fake sandbox stand in for the real ones. `stop` and `status` work. The program needs Python 3.11 or later (the Mac currently has only 3.9.6).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `start` runs in the background, `stop` ends it and `status` reports it; it refuses to start on Python older than 3.11, and how to install a suitable Python is documented
- [ ] Settings are read from `factory/config.json` with the spec's defaults
- [ ] One queue line is marked `- [x] … → <job-id>` and `job.json`, written only by the orchestrator, records the source and walks the spec's states
- [ ] Review and approval verdicts arrive as structured data, and the orchestrator writes `review-*.md` and `decision.md` from them
- [ ] The queue source, job running, agent calling, sandboxes, publishing and host are separate parts
- [ ] A test runs the whole job life with the fakes
