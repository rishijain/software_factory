# Ways to drive Claude agents from code

Research for ticket `issues/03-driving-agents-from-code.md`. Docs fetched 2026-12-31; the local CLI is `claude` 2.1.358.
Nothing here was run against a model: these are documented behaviours. Items marked **untested** need a spike.

## Short answer

- Both routes work. The [Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) (Python or TypeScript) is a library that runs the Claude Code binary; [`claude -p`](https://code.claude.com/docs/en/headless) is the same agent loop from the command line.
- **Suggested shape:** ordinary code starts **one top-level session per agent** (not one session that spawns subagents). Code then owns parallelism, resume, verdicts and failures, as the map requires ("Ordinary code decides each step").
- **Suggested library:** Python Agent SDK, to match the existing `factory/*.py`. This is a recommendation for ticket 05, not a decision.

## SDK against `claude -p`

| Need | Agent SDK (Python) | `claude -p` |
|---|---|---|
| Load an agent | `system_prompt`, `allowed_tools`, `model` from the parsed file | `--agent <name>` |
| Four reviewers in parallel | four concurrent `query()` calls | four processes |
| Resume the builder | `resume=<session_id>` | `--resume <session_id>` |
| Verdict | `output_format` -> `structured_output` | `--json-schema` + `--output-format json` |
| Limits and failures | typed `ResultMessage`, `RateLimitEvent`, `ResultError` | JSON / `stream-json`, parsed by hand |
| Hooks | in-process callbacks, or settings hooks | command/HTTP hooks via `--settings` |

## 1. Loading the agent files

- CLI: `--agent <name>` makes the main thread take on the subagent's prompt, tool restrictions and model. The agent's prompt **replaces** the Claude Code system prompt; `CLAUDE.md` still loads ([sub-agents](https://code.claude.com/docs/en/sub-agents), "Run the whole session as a subagent"). `--agents` takes definitions as JSON or, with `-p`, a JSON file ([CLI reference](https://code.claude.com/docs/en/cli-reference)).
- SDK: filesystem agents in `.claude/agents/` are read when `setting_sources` includes their source, and `agents=` definitions override them ([subagents](https://code.claude.com/docs/en/agent-sdk/subagents)). These are *subagents*. TypeScript has an `agent` option for the main thread ([TS reference](https://code.claude.com/docs/en/agent-sdk/typescript)). I found no such field in the [Python reference](https://code.claude.com/docs/en/agent-sdk/python); either parse the file and pass body/tools/model as options, or pass `extra_args={"agent": "builder"}` (**untested**).
- Omitting `setting_sources` loads user, project and local settings, like the CLI. `[]` loads none of them, but managed settings and `~/.claude.json` are still read ([Claude Code features](https://code.claude.com/docs/en/agent-sdk/claude-code-features)). For an unattended run, do not load `user`: it brings the engineer's own hooks, plugins and skills.
- The SDK's default system prompt is minimal and omits Claude Code's safety instructions; `claude -p` uses the full one ([system prompts](https://code.claude.com/docs/en/agent-sdk/modifying-system-prompts)). Using an agent body as the whole prompt is therefore the same choice `--agent` makes.
- **Working directory matters.** The agent files and their `factory/...` relative paths assume the factory home. If `cwd` moves into a worktree (better for confinement), pass agent definitions from code and use absolute paths. Without `--bare`, `-p` also runs the hooks and MCP servers configured in whatever folder it starts in, with no trust prompt ([headless](https://code.claude.com/docs/en/headless)).
- `--bare` skips that discovery, but it ignores the subscription login **and** `CLAUDE_CODE_OAUTH_TOKEN`, and does not run hooks. It is unusable here. The docs say `--bare` **will become the default for `-p`** in a future release ([headless](https://code.claude.com/docs/en/headless)), so pin the version and re-check on upgrades. This is a point for the SDK, whose bundled binary is pinned to the package version ([hosting](https://code.claude.com/docs/en/agent-sdk/hosting)).
- On macOS the `Grep` and `Glob` tools are absent by default; naming them in `--tools` or `--allowedTools` restores them ([tools reference](https://code.claude.com/docs/en/tools-reference#glob-tool-behavior)). Most factory agents list both.

## 2. Four reviewers in parallel

- **Separate sessions (suggested):** one session is one subprocess with its own transcript, and `cwd` can differ per call ([hosting](https://code.claude.com/docs/en/agent-sdk/hosting)). `asyncio.gather` over four calls gives "wait for all" in code.
- Sizing: the docs suggest starting at 1 GiB RAM and 1 CPU per agent ([hosting](https://code.claude.com/docs/en/agent-sdk/hosting)). Three jobs in review means 12 processes. Measure on the Mac, and consider a global agent cap separate from the job cap.
- **One session with four subagents:** also supported, but Claude decides when and how many to spawn, subagents run in the background by default, and the parent may summarize their reports ([subagents](https://code.claude.com/docs/en/agent-sdk/subagents)). It also puts model judgment back into the control flow.
- `claude -p` waits at most 10 minutes for background work after its turn, then stops it and can still exit 0 ([headless](https://code.claude.com/docs/en/headless)). A builder that backgrounds a long test run can hit this. `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` removes background runs ([env vars](https://code.claude.com/docs/en/env-vars)).

## 3. Resuming the builder across rounds

- Every result carries `session_id`, on success and on error. Pass it to `resume` / `--resume` to get the full history back ([sessions](https://code.claude.com/docs/en/agent-sdk/sessions)). The CLI can also choose the ID up front with `--session-id <uuid>` ([CLI reference](https://code.claude.com/docs/en/cli-reference)). Store it in `job.json`; this survives an orchestrator restart, unlike today's in-session `SendMessage`.
- Transcripts live under `~/.claude/projects/<encoded-cwd>/`, so resume from the **same `cwd`**. Moving hosts (V2) needs the file copied or a [session store](https://code.claude.com/docs/en/agent-sdk/session-storage) ([sessions](https://code.claude.com/docs/en/agent-sdk/sessions)).
- The system prompt is recorded on the first request and reused on resume until compaction, so editing `builder.md` mid-job has no effect on that job ([CLI reference](https://code.claude.com/docs/en/cli-reference)). Pass the same tools and permissions again on each resume.
- Sessions persist the conversation, not the files ([sessions](https://code.claude.com/docs/en/agent-sdk/sessions)). Today's fallback (fresh builder that re-reads the job files) still works if a transcript is lost.
- Resuming a *subagent* means resuming the parent and asking Claude to resume it by agent ID ([subagents](https://code.claude.com/docs/en/agent-sdk/subagents#resume-subagents)). More fragile than resuming a top-level session.

## 4. Machine-readable verdicts

- Pass a JSON Schema (`output_format`, or `--json-schema`); the validated object is in `structured_output` on the result ([structured outputs](https://code.claude.com/docs/en/agent-sdk/structured-outputs)). Example: `{"verdict": "PASS"|"CHANGES", "findings": [...]}`; approver: `APPROVE`|`ESCALATE`.
- Success check: `subtype == "success"` **and** `is_error` false **and** `structured_output` present. `subtype` alone is not enough; a failed API request can end as `success` with `is_error: true`. Failed validation retries end as `error_max_structured_output_retries` (same page).
- Code can then set `job.json` from the object. Keep the review `.md` files: the builder and dashboard read them.
- **Untested:** that an agent whose `tools:` list is restricted can still call the `StructuredOutput` tool when it runs as the main thread.

## 5. Usage limits and failures

- **Plan limits:** messages read `You've hit your session limit · resets 3:45pm` (also weekly, Opus, Sonnet). Session and weekly limits are shared across models ([errors](https://code.claude.com/docs/en/errors#youve-hit-your-session-limit)). All parallel agents and the engineer's own use draw on the same allowance.
- **Structured signal:** `RateLimitEvent` with `status` (`allowed`, `allowed_warning`, `rejected`), `resets_at`, `rate_limit_type`, `utilization` ([Python reference](https://code.claude.com/docs/en/agent-sdk/python)). Code can stop starting agents on a warning and sleep until `resets_at`.
- **Result fields:** `subtype`, `is_error`, `api_error_status`, `terminal_reason`, `stop_reason`. Error subtypes: `error_during_execution`, `error_max_turns`, `error_max_budget_usd`, `error_max_structured_output_retries`. Python raises `ResultError` after an error result; check `stop_reason`, then `terminal_reason`, then `subtype` ([Python reference](https://code.claude.com/docs/en/agent-sdk/python)). A refusal can look like `success`.
- Assistant/retry error categories include `rate_limit`, `overloaded`, `authentication_failed`, `billing_error`, `server_error` ([headless, "Handle API retries"](https://code.claude.com/docs/en/headless#handle-api-retries)).
- **Waiting inside the process:** `CLAUDE_CODE_RETRY_WATCHDOG=1` keeps retrying 429/529 and waits for plan limits to reset (cap with `CLAUDE_CODE_RETRY_WATCHDOG_MAX_USAGE_LIMIT_WAIT_MS`); `api_retry` events then carry `usage_limit.resets_at` ([errors](https://code.claude.com/docs/en/errors#tune-retry-behavior)). Leaving it unset and scheduling in code is simpler to show on a dashboard. That choice belongs to ticket 10.
- **Runaway and hang protection:** `max_turns` / `--max-turns` (no limit by default) and `max_budget_usd` (an estimate) ([CLI reference](https://code.claude.com/docs/en/cli-reference)). Add a wall-clock timeout in the orchestrator. Stop with `interrupt()` or SIGINT; SIGTERM leaves the turn with no result ([headless](https://code.claude.com/docs/en/headless#stop-a-run-with-sigterm)).
- A missing output file is still possible after `success`; keep today's check (retry once, then `needs-human`).

## 6. Subscription authentication

- `claude setup-token` makes a one-year OAuth token for `CLAUDE_CODE_OAUTH_TOKEN`, for Pro/Max/Team/Enterprise, meant for "CI pipelines and scripts". Without it, the normal `/login` credential (macOS Keychain) is used ([authentication](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token)).
- `ANTHROPIC_API_KEY` outranks the subscription. The orchestrator should remove it from the agents' environment or check for it at startup ([authentication](https://code.claude.com/docs/en/authentication#authentication-precedence)).
- Anthropic's help center (article dated 2026-10-30) says the Agent SDK and `claude -p` signed in with a plan **still draw from subscription limits** ([article](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)). Max/Ultra/Team monthly API credits apply only with an API key.
- **Tension to settle in ticket 01:** the SDK docs say developers building products with the Agent SDK should use API keys, and may not offer claude.ai login or route other users' requests through plan credentials; plan limits "assume ordinary, individual usage" ([legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)). A personal tool on your own Mac with your own login is not offering login to others, but I found no sentence that explicitly approves an unattended personal orchestrator.

## 7. Confinement hooks

(Ticket 02 covers confinement itself; this is only what each calling route can enforce.)

- `PreToolUse` hooks can deny a call, apply even in `bypassPermissions`, and receive `agent_id`/`agent_type` inside subagents ([SDK hooks](https://code.claude.com/docs/en/agent-sdk/hooks), [permissions](https://code.claude.com/docs/en/agent-sdk/permissions)). SDK callbacks run in the orchestrator's process.
- **Hooks fail open by default.** A crash, timeout, bad JSON or any exit code other than 2 lets the call proceed. Set `on_failure="block"` (Python SDK 0.2.177+) / `onFailure: "block"` ([SDK hooks](https://code.claude.com/docs/en/agent-sdk/hooks), [hooks](https://code.claude.com/docs/en/hooks)).
- Unattended permissions: `permission_mode="dontAsk"` plus `allowed_tools` denies anything that would prompt ([permissions](https://code.claude.com/docs/en/agent-sdk/permissions)). `allowed_tools` does **not** restrict `bypassPermissions`; do not use that mode.
- A hook that inspects Bash command text is not a boundary. The Bash sandbox covers only shell commands; Read/Edit/Write, hooks and MCP servers run outside it, and Anthropic states it "isn't a security boundary", pointing to a container or VM ([sandboxing](https://code.claude.com/docs/en/sandboxing)).
- If the sandbox is used anyway: set `failIfUnavailable: true` and `allowUnsandboxedCommands: false`, and deny reads of secrets yourself. GitHub CLI, git HTTPS and npm credentials and the Keychain are **not** hidden by default ([sandbox reference](https://code.claude.com/docs/en/sandbox-reference#credentials-hidden-by-default)).
- A `claude -p` run started from a Bash command does not inherit `CLAUDE_CODE_OAUTH_TOKEN`; `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` additionally strips recognised credentials from subprocesses but leaves GitHub tokens ([env vars](https://code.claude.com/docs/en/env-vars)). Give the agent process an environment without them.

## Spikes before the spec

1. One reviewer via the SDK with its `tools:` list, `output_format` and `dontAsk`: does the verdict come back and the review file get written?
2. Build, kill the orchestrator, resume by `session_id` from the same worktree.
3. Four reviewers at once on the subscription: what `RateLimitEvent`s arrive, peak memory, share of the 5-hour window used.
4. Confirm a `PreToolUse` deny with `on_failure="block"` holds when the callback raises.
