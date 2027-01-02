# 01: Check the agent-call assumptions

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** Find out, with real calls in a real sandbox, whether the factory's agents can be called the way the spec assumes. The result is written down so later tickets can rely on it, and the spec is corrected if an assumption is wrong.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `claude -p --agent` with a factory agent file, together with `--json-schema`, returns a structured result, or a working alternative is recorded
- [x] Four reviewers run at once in one 6 GB sandbox, with the outcome and memory use recorded
- [x] The spec reflects anything that turned out differently

## Answer

Tested 2027-01-01 with real calls on the subscription, `sbx` 0.57.0, Claude Code 2.1.306 (the template's version),
template `factory-invoicemanagement:v1`, only `api.anthropic.com` allowed. Scripts and logs: [assets/01](../assets/01/).

### `--agent` with `--json-schema`

**It does not work with today's agent files.** The call exits 0 with `is_error: false` and no structured result,
because a file's `tools:` list also removes the `StructuredOutput` tool that returns it.

This call works:

    claude -p "<prompt>" --agents "$JSON" --agent reviewer-code --tools Read,Grep,Glob,Bash,Write \
      --strict-mcp-config --permission-mode bypassPermissions --output-format stream-json --verbose \
      --json-schema "$SCHEMA" < /dev/null

- `$JSON` is built from the factory's agent files, with `StructuredOutput` added to each tool list
  ([agents_json.py](../assets/01/agents_json.py)).
- **Pass agents inline, not as files.** With a factory file in `~/.claude/agents`, a project's own
  `.claude/agents/` file of the same name silently replaced it, with every tool. Inline `--agents` beat the
  project copy and the project's `CLAUDE.md` was still read.
- `--setting-sources user` is not the fix: the run returned no structured result, and whether it reads
  `CLAUDE.md` was not established.
- **Pass `--tools` too.** Without it, `Grep` and `Glob` were missing although the agent listed them.
- The agent's `model: sonnet` was honoured (it resolved to `claude-sonnet-5-5`).
- `--resume` kept the agent's prompt and tools.
- An unknown agent name fails with exit 1.

### Four reviewers in one 6 GB sandbox

**They fit.** All four ran at once on a staged 17-file diff (the last two `invoicemanagement` commits), each
returned a structured verdict, and there were no permission denials. Done in 29s. Memory use peaked at 1207 MB
of 6011 MB (221 MB idle), sampled once a second; there is no swap. The four calls' estimated cost was $0.46,
and the five-hour window went from about 2-4% to 5%.

Not covered: the project has no system tests, so no browser ran during the sampling; a larger suite; long
reviews. The kernel log couldn't be read, but all four exited 0. Ticket 17 measures memory under real load.

### Seen on the way

- `bin/brakeman` crashes with only Claude reachable, because it checks for a newer version. `--no-ensure-latest`
  avoids it. A project's notes should say so.
- `db:test:prepare` prints `PG::ObjectInUse` in `invoicemanagement` even when run alone, probably because its test
  `primary` and `queue` share one database. The tests still pass. It is the project's, not the factory's.
- These results are for 2.1.306. Check them again on the version the base image pins.
