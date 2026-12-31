# Prove a confined agent runs on the chosen credential

Label: wayfinder:task
Status: resolved
Assignee: rishijain
Blocked by: 04, 05, 14

## Question

Run one real agent inside the chosen confinement on the chosen credential, and show that the things it must not reach are unreachable. The engineer supplies any credential.

## Comments

From "How agents are confined", to check with `sbx`: `claude -p` runs unattended; no token is readable inside; the Mac, dashboard and home network are unreachable; unlisted sites are blocked while web search works; Postgres, Redis and a Chromium screenshot work inside.

From "Language and how agents are called": `claude -p` through `sbx exec` is provisional. Also check that the Python side gets back a machine-readable verdict from an agent with a restricted tool list, can resume that session, and can tell a failure or usage limit apart from success. If this doesn't work, reopen that ticket.

From "The life of a job": also check that half-finished changes can be fetched out after an agent is killed, and that a new sandbox can carry on from them.

From "Subscription or API key": test the subscription first (the default). Check which sign-in keeps the token outside the sandbox: `sbx`'s own login, or a `claude setup-token` token. The API key path also needs a test if the engineer can supply a key.

From "Usage limits and spending caps": check whether `claude -p --output-format stream-json` reports an early limit warning (`rate_limit_event`) on the chosen sign-in, and that a limit can be told apart from other failures, with its reset time.

## Answer

Tested 2026-12-31 on macOS 26.6 (Apple silicon), `sbx` 0.57.0, throwaway repo. **The chosen confinement and call method work, with a different sign-in and sandbox setup from what was assumed.**

### The setup that works

- **Sandbox:** `sbx create --clone --name <n> -t docker/sandbox-templates:claude-code shell <repo>`. Not the built-in `claude` agent.
- **Credential:** a `claude setup-token` token, held on the Mac: `sbx secret set-custom --host api.anthropic.com --env CLAUDE_CODE_OAUTH_TOKEN --placeholder sk-ant-oat01-sbx-placeholder --value-stdin`. Inside there is only the placeholder. The `--placeholder` value is what the sandbox sees, so it must never be the token.
- **Network:** `sbx policy init deny-all`, then per sandbox `sbx policy allow network --sandbox <n> api.anthropic.com:443`.
- **Calls:** `sbx exec <n> bash -c 'claude -p ... --strict-mcp-config < /dev/null'`.

### Do not use `/login` with the `claude` agent

The token stays outside, but the proxy attaches it to any request to `api.anthropic.com`, and it carries the whole account. Read-only calls from inside returned the profile, connectors, cloud triggers, files and the list of Claude Code sessions, including ones on the engineer's Mac. Writing to a session was not tried. That agent also adds 8 allowed hosts and an MCP gateway with `mcp-add`. With a `setup-token` token every one of those account calls is refused. With that token the built-in `claude` agent says "Not logged in": its proxy drops the header.

### Passed

- Unattended run; `stream-json`; `--json-schema` returns a machine-readable verdict with `--tools "Read,Grep,Glob"`; `--resume` works, also after stopping and starting the sandbox.
- Failures are tellable apart: exit 1 with `is_error`, `api_error_status` (401 bad token, 404 bad model) or `subtype: error_max_budget_usd`. `subtype` is `success` on API errors, so check `is_error`.
- `rate_limit_event` reports status, reset time and utilization for the five-hour and weekly windows.
- No Mac home folder or SSH keys; unlisted sites, the host and a LAN address are blocked; bypassing the proxy fails even as root. Web search works.
- Commits come out with `git fetch sandbox-<n>`, files with `sbx cp`. A patch of unfinished work applies in a new sandbox.
- Postgres 18, Redis and a headless Chromium screenshot work.

### Carry into the spec

- **Killing `sbx exec` leaves the agent running inside.** Stop the sandbox to stop a step (time limits, Stop button, `stop`). Uncommitted files survive a stop.
- `--clone` mounts the source repo read-only inside, untracked `.env` included. Clone from the orchestrator's own clone.
- The template ships Claude Code 2.1.306 (the Mac has 2.1.358): pin the version.
- The template is Ubuntu 26.04 arm64. Its Docker and GitHub apt sources must be removed or `apt-get` errors. Playwright needs `PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64` and, for its download, `storage.googleapis.com`, a very broad host: better to bake browsers into the sandbox image. No Docker daemon runs in the `shell` agent sandbox.
- A background server left running can keep `sbx exec` from returning (seen once; the cause is inferred).

### Not tested

The API key path (no key supplied); what an actual usage limit looks like when it ends a run; an inner Docker engine; `--max-budget-usd` beyond an immediate trip.

