# The web for research sandboxes only

Research for [ticket 02](../issues/02-web-for-research-sandboxes.md), 2027-01-02. Docs fetched that day. No sandbox was started or removed and no policy, secret or setting was changed, so **nothing about an open sandbox has been tried**.

Markers: **[verified]** read or run on this Mac (`sbx` v0.57.0, read-only commands; the repo's code). **[doc]** a primary source says it. **[inferred]** my reading of the sources. **[untested]** needs an experiment.

## Answer

- **Yes, per sandbox.** `sbx policy allow network --sandbox <name> "**"` opens one sandbox; others keep their own rules. **[doc]** **[untested]**
- **Do not rely on `**` to keep the Mac and home network closed.** Add sandbox-scoped deny rules (below). I found no documented TCP block that survives an allow-all.
- **Turn off SSH agent forwarding** before opening the web, or allow only ports 80 and 443.
- **WebFetch** connects from inside the sandbox, so it needs the open rule. **WebSearch** runs at Anthropic and needs only `api.anthropic.com`. **[doc]**
- **Whether both work on a setup-token is untested.** No doc I read excludes it.

## 1. One sandbox open, the others closed

**Today [verified]** (`sbx policy ls --wide`, `sbx policy check network`): there is no global network allow rule, only the implicit deny. `example.com:443`, `192.168.1.1:80`, `localhost:8765` and `github.com:22` are all denied. No sandboxes existed at the time. `sandboxes.py` adds rules per sandbox: the project's `job_hosts` and `api.anthropic.com:443`.

**Per-sandbox open rule [doc]**
- `--sandbox` scopes a rule to one sandbox, and `**` means all hosts. A bare `*` is invalid. (`sbx policy allow network --help`; [local rules](https://docs.docker.com/ai-governance/local/network-rules/))
- A destination is allowed if any rule allows it; a deny from any source wins. ([local policy](https://docs.docker.com/ai-governance/local/))
- Removing a sandbox removes its rules. ([local rules](https://docs.docker.com/ai-governance/local/network-rules/#allow-or-block-a-destination-for-one-sandbox))
- A host with no port matches every port; `host:443` matches only that port. ([rule syntax](https://docs.docker.com/ai-governance/reference/network-rules/))
- TCP only by default. UDP is off (experimental) and ICMP is always blocked. ([isolation](https://docs.docker.com/sandboxes/security/isolation/))

Without `--sandbox` the rule is global and code jobs would gain the web too. An organization policy, if one ever applied, would override local allows ([network access](https://docs.docker.com/sandboxes/network-access/)); `policy check` reports "Local policy only" here **[verified]**.

## 2. What stays blocked

| Destination | Under `**` alone | What to do |
| - | - | - |
| Other sandboxes, host Docker, host files outside the clone mount | Blocked, not changeable by policy **[doc]** ([defaults](https://docs.docker.com/sandboxes/security/defaults/)) | Nothing |
| The Mac's localhost, including the dashboard | **Assume reachable** as `host.docker.internal` **[inferred] [untested]** | Deny `localhost` and loopback ranges |
| Home network, link-local, VPN addresses | **Assume reachable [untested]** | Deny the private ranges |
| SSH (port 22) anywhere | Open, with the forwarded SSH agent **[inferred]** | Disable forwarding, or limit ports |

**Localhost**
- `host.docker.internal` reaches host services; the proxy rewrites it to `localhost`, and policy is matched on `localhost`. ([development](https://docs.docker.com/sandboxes-cli/workflows/development/)) **[doc]** Confirmed: `sbx policy check network host.docker.internal:8765` reports `Denied: localhost:8765` **[verified]**. So `**` should match it **[inferred]**.
- `gateway.docker.internal:8765` is *not* rewritten by `policy check` **[verified]**. Where it leads is **[untested]**.
- The dashboard's header checks do not stop an agent. `dashboard.py` requires a localhost `Host` and a matching `Origin`, which protects against web pages in a browser; a program such as `curl` can send any headers **[verified in code; reaching it is untested]**. An agent that reaches the port could approve its own job. The network rule is the only barrier.

**Private networks**
- The same development page says 127.0.0.1 and the machine's LAN IP "are not reachable from inside the sandbox" **[doc]**. It does not say whether that holds after an allow-all, or anything about other LAN devices such as the router.
- The one hard local-network block I found, applied before policy, is documented for **UDP only** ([UDP rules](https://docs.docker.com/ai-governance/local/network-rules/#allow-outbound-udp)) **[doc]**.
- CIDR deny rules are also checked against the address an allowed hostname resolves to, so a public name pointing at a private address is caught. Not so for connections through an upstream proxy that resolves names. (`sbx policy deny network --help`) **[doc]** No `sbx` proxy setting is set here **[verified]**.

**Proposed rules [untested as a set]**

```
sbx policy allow network --sandbox NAME "**:443,**:80"
sbx policy deny network --sandbox NAME "localhost,127.0.0.0/8,0.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,169.254.0.0/16,100.64.0.0/10,fc00::/7,fe80::/10,gateway.docker.internal,**.local"
```

- `**` with a port is not shown in the docs **[untested]**. If refused, use `"**"` and rely on the SSH setting.
- `sbx create --deny-network` adds the denies at creation, before anything runs ([local rules](https://docs.docker.com/ai-governance/local/network-rules/)) **[doc]**.
- These ranges do not cover home devices with public IPv6 addresses **[inferred]**.
- After adding them, `sbx policy check network --sandbox NAME <target>` tests the decision without sending traffic. It is not documented to resolve names, so also try real connections from inside.

**SSH agent**
- Forwarding is on by default: any process in a sandbox can ask the host's agent to authenticate or sign; keys are not readable ([isolation](https://docs.docker.com/sandboxes/security/isolation/#credential-isolation)) **[doc]**. It is on here (`ssh.agentForwardingEnabled` is `true`) **[verified]**, and `sbx.py` does not turn it off.
- Network policy still governs outbound SSH ([Git workflows](https://docs.docker.com/sandboxes-cli/workflows/git/)) **[doc]**. Today that closes it; `**` would open it. With a GitHub key loaded, an agent could push as the engineer **[inferred]**. The agent in my shell held no keys when checked **[verified]**; that can change.
- Fix: `sbx settings set ssh.agentForwardingEnabled false`, then `sbx daemon restart` ([settings](https://docs.docker.com/sandboxes-cli/configuration/settings/)). It is global, and the factory's code does not use SSH **[inferred]**.

**Open web means open exit.** The agent can send anywhere whatever it can read: the research repo clone and its job inputs (`job.json`, `project.md`, `policy.md`) **[inferred]**. The Claude token stays on the host: the sandbox holds a placeholder that the proxy swaps only for requests to the secret's own host (`sbx secret set-custom --help`, [injection](https://docs.docker.com/sandboxes/credentials/injection/)) **[doc]**. Keep it that way: don't enable `secret.allowPlaintextHTTP`. Web pages are also untrusted input to an agent that can run commands.

## 3. WebSearch and WebFetch

| | WebFetch | WebSearch |
| - | - | - |
| Where the request is made | From the CLI, inside the sandbox **[inferred]** from the docs below | On Anthropic's servers **[doc]** |
| Network needed | The target site, plus `api.anthropic.com` | `api.anthropic.com` |

- WebSearch "runs a query against Anthropic's web search backend" and returns titles and URLs; reading a result takes WebFetch ([tools reference](https://code.claude.com/docs/en/tools-reference#websearch-tool-behavior)) **[doc]**.
- WebFetch first sends the hostname to `api.anthropic.com` for a blocklist check ([data usage](https://code.claude.com/docs/en/data-usage#webfetch-domain-safety-check)) and uses a model call to read the page ([tools reference](https://code.claude.com/docs/en/tools-reference#webfetch-tool-behavior)) **[doc]**.
- The page itself is fetched locally: WebFetch refuses `localhost`, and in a cloud session the session's network rules must allow the domain ([same page](https://code.claude.com/docs/en/tools-reference#fix-a-failed-webfetch-request)) **[doc]**. So it follows the sandbox's policy.
- Neither needs `claude.ai` or `platform.claude.com` for a token passed in the environment **[inferred]** from the [host table](https://code.claude.com/docs/en/network-config#network-access-requirements).

**Setup-token**
- The documented limits of a `setup-token` token are no Remote Control and no claude.ai connectors; web tools are not mentioned ([authentication](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token)) **[doc]**.
- WebSearch is listed as available on the Claude API (not Bedrock); no statement covers subscription tokens either way. **Untested.**
- Factory agents have had no web tools, so no past run shows it.

**Factory wiring to check [untested]**
- The research agent's file must list `WebSearch` and `WebFetch` under `tools`; `agents.py` passes that list as `--tools`. It already uses `bypassPermissions`, so no prompt should block a fetch.
- On claude.ai accounts, Claude Code 2.1.287+ may route fetches through a built-in `web-fetch` subagent, leaving `WebFetch` out of the main tool list ([tools reference](https://code.claude.com/docs/en/tools-reference#the-web-fetch-subagent)) **[doc]**. The base image pins 2.1.306 **[verified]**. The factory passes no `Agent` tool, so look at the `system/init` event; if needed, deny `Agent(web-fetch)`.

## Experiment to run (one throwaway sandbox, when the factory is idle)

1. Add the rules above. From inside: public HTTPS works; the dashboard via `host.docker.internal`, `gateway.docker.internal` and the Mac's LAN IP, the router, and `github.com:22` all fail.
2. A second sandbox with today's rules still cannot reach `example.com`.
3. With the saved setup-token, `claude -p --tools WebSearch,WebFetch` does one search and one fetch; check `system/init` and `sbx policy log NAME`.
4. With forwarding off, `ssh-add -l` inside reports no agent.
