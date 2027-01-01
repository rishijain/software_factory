# 05: A job runs in real sandboxes with real agents

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A queued job for a Rails project reaches `ready` with real agents, each confined to a Docker Sandbox with only the allowed hosts. The builder's staged change is what the reviewers and approver see.

**Blocked by:** 01 (Check the agent-call assumptions); 02 (One queue line becomes a ready job, with fakes); 04 (Base image and project templates)

**Status:** ready-for-agent

- [ ] Sandboxes are created as in the spec, with only the project's job hosts and `api.anthropic.com:443` allowed, and Postgres started in every new or restarted one
- [ ] One builder sandbox per job, resumed each round and stopped during review and approval; one fresh sandbox shared by a round's reviewers; a fresh one for the approver
- [ ] Step inputs go into a folder outside the clone and reports come back out
- [ ] The staged change travels as a binary patch, so `git diff --cached` works for reviewers and approver
- [ ] Agents are called as recorded in ticket 01: inline `--agents` with `StructuredOutput`, plus `--tools`
- [ ] A run counts as successful only if `is_error` is false and the structured result is present
- [ ] A crash, time limit or missing report is retried once with a fresh session, then `needs-human` with the reason; stopping a step stops its sandbox
- [ ] `start` refuses if `sbx` allows any host by default or the chosen credential is missing; the orchestrator never handles the real credential
- [ ] Agent prompts in `.claude/agents/` are edited for the new paths, structured verdicts and screenshots
