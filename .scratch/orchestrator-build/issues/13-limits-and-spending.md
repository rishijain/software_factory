# 13: Usage limits and spending caps

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** When a limit is reached the factory waits and resumes by itself, and with an API key it never spends past the engineer's caps.

**Blocked by:** 05 (A job runs in real sandboxes with real agents); 06 (Review rounds and the engineer's decisions)

**Status:** ready-for-agent

- [ ] A usage limit, weekly included, saves unfinished work, removes sandboxes and resumes after the reset; publishing and CI watching carry on once built
- [ ] After a `rate_limit_event` warning no new jobs start until the reset
- [ ] The dashboard shows the limit wait and until when
- [ ] It never moves to paid usage or switches credential
- [ ] With `api_key`, `start` requires a daily limit; reaching it waits until the next day or a raised limit; a run that hits its own cap goes to `needs-human` with no retry
- [ ] What a real limit ending a run looks like is recorded; until observed, it is covered by fakes. The API key path may remain untested against the real API
