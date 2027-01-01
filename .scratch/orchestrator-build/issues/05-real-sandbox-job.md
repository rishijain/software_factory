# 05: A job runs in real sandboxes with real agents

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A queued job for a Rails project reaches `ready` with real agents, each confined to a Docker Sandbox with only the allowed hosts. The builder's staged change is what the reviewers and approver see.

**Blocked by:** 01 (Check the agent-call assumptions); 02 (One queue line becomes a ready job, with fakes); 04 (Base image and project templates)

**Status:** resolved

- [x] Sandboxes are created as in the spec, with only the project's job hosts and `api.anthropic.com:443` allowed, and Postgres started in every new or restarted one
- [x] One builder sandbox per job, resumed each round and stopped during review and approval; one fresh sandbox shared by a round's reviewers; a fresh one for the approver
- [x] Step inputs go into a folder outside the clone and reports come back out
- [x] The staged change travels as a binary patch, so `git diff --cached` works for reviewers and approver
- [x] Agents are called as recorded in ticket 01: inline `--agents` with `StructuredOutput`, plus `--tools`
- [x] A run counts as successful only if `is_error` is false and the structured result is present
- [x] A crash, time limit or missing report is retried once with a fresh session, then `needs-human` with the reason; stopping a step stops its sandbox
- [x] `start` refuses if `sbx` allows any host by default or the chosen credential is missing; the orchestrator never handles the real credential
- [x] Agent prompts in `.claude/agents/` are edited for the new paths, structured verdicts and screenshots

## Answer

Built 2027-01-01. Checked with real agents on a throwaway copy of `invoicemanagement`: queue lines reached
`ready` with no retries (about 2 minutes each once the template existed), the builder resumed its session in a
stopped and restarted sandbox with Postgres up, took a screenshot, and `stop` during a review left no sandbox
or process behind. A time limit and a crashed run were tested only with a stand-in for `sbx`.

- The first builder run skipped screenshots without saying why. Its prompt now says they are required.
- Reviewers share a sandbox, so one reviewer's time limit stops the others too. They are run again without it
  counting against them.
- Each run's full output is kept in `jobs/<id>/logs/`.

Left for later tickets:

- **07:** sandbox output is barely guarded yet (screenshot names, sizes and links are), and reviewers see the
  change's own `CLAUDE.md` and `.claude/`.
- **12:** a job stopped partway stays in its state, and a crash can leave a `factory-job-*` sandbox behind.
- **13:** `daily_usd_limit` is required with an API key but not enforced; only the per-run cap is.
