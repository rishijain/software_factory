# 01: Check the agent-call assumptions

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** Find out, with real calls in a real sandbox, whether the factory's agents can be called the way the spec assumes. The result is written down so later tickets can rely on it, and the spec is corrected if an assumption is wrong.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `claude -p --agent` with a factory agent file, together with `--json-schema`, returns a structured result, or a working alternative is recorded
- [ ] Four reviewers run at once in one 6 GB sandbox, with the outcome and memory use recorded
- [ ] The spec reflects anything that turned out differently
