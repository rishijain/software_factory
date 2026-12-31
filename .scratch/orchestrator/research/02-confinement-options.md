# Ways to confine an agent on a Mac

Research for [ticket 02](../issues/02-confinement-options.md). Pages fetched 2026-12-31. No containers or VMs were run and no confinement was tried, so nothing here is verified by experiment.

Markers: **[doc]** a primary source says it. **[local]** read on this Mac. **[inferred]** my reading of the sources. **[test]** needs an experiment.

This Mac **[local]**: macOS 26.6, arm64, Claude Code 2.1.358, Docker 29.10.1, Colima 0.10.3, Lima 2.3.1. No Apple `container` or Tart installed.

The target from [map.md](../map.md): agents get no access to the engineer's files, SSH keys or GitHub login.

## Summary

| Option | Confines | Claude credential hidden from the agent? | Tests and screenshots | Linux server |
| - | - | - | - | - |
| Claude Code Bash sandbox | Shell commands only | Token files hidden from shell commands; Keychain not covered | Run natively; localhost and Chrome need loosening | Yes (bubblewrap) |
| Sandbox runtime (`srt claude`) | Whole Claude process | No, the process needs it | As above | Yes, beta |
| Container (dev container / own image) | Whole session | No by default | Need Linux toolchain and Chromium | Yes |
| Docker Sandboxes (`sbx`, microVM) | Whole session, own kernel | Yes, per docs, with managed OAuth | As container, plus own Docker engine | Ubuntu 24.04+ with KVM |
| Own VM (Lima/Colima, Apple `container`) | Whole session, own kernel | No by default | As container | Lima yes; Apple `container` no |
| Separate macOS user | Files and Keychain by Unix permissions; not network | No (the agent's user holds it) | Native | Same idea, different setup |
| Claude Code cloud sessions | Whole session, Anthropic VM | Subscription used by Anthropic's service | Not on your infrastructure | Not applicable |

## 1. Claude Code's Bash sandbox

**What it blocks [doc]**
- It covers only Bash, PowerShell and Monitor commands and their children. Read, Edit, Write, WebFetch, hooks, MCP servers and others run outside it. ([overview](https://code.claude.com/docs/en/sandboxing), [reference](https://code.claude.com/docs/en/sandbox-reference#what-runs-outside-the-sandbox))
- Anthropic states it "isn't a security boundary" and that whoever chooses the commands, for example through a malicious repository, can get around it. It is "not sufficient for fully unattended runs". ([overview](https://code.claude.com/docs/en/sandboxing), [environments](https://code.claude.com/docs/en/sandbox-environments))
- Writes: working directories and a temp folder. Reads: **most of the machine**. Some credential folders (`~/.ssh`, `~/.aws`, `~/.gnupg`, Claude's token files and others) are hidden, but GitHub CLI, npm, Git HTTPS and Docker credentials, environment variables and the **macOS Keychain** are not. `permissions.blockReadsOutsideWorkingDirectories` and `sandbox.credentials` tighten this. ([reference](https://code.claude.com/docs/en/sandbox-reference#credentials-hidden-by-default))
- By default Claude may retry a failed command unsandboxed, and in auto mode this can happen without asking. Set `allowUnsandboxedCommands: false`. If the sandbox cannot start, commands run unsandboxed unless `failIfUnavailable: true`. Unlisted hosts are refused outright only with `network.strictAllowlist`. ([setup](https://code.claude.com/docs/en/sandbox-setup))

**Authentication [doc]**: Claude itself runs outside the sandbox and logs in normally. A `claude -p` started from a Bash command does not inherit `CLAUDE_CODE_OAUTH_TOKEN` ([env vars](https://code.claude.com/docs/en/env-vars#what-the-subprocess-environment-scrub-removes)). Variables and files can be denied or "masked" (proxy swaps in the real value); masking needs experimental TLS termination, and file masking becomes a plain deny on macOS ([settings](https://code.claude.com/docs/en/settings-reference#sandbox-credentials)).

**Tests and screenshots**
- **[doc]** On macOS, listening on or connecting to localhost needs `allowLocalBinding`, which opens **every** localhost port. `docker` must be excluded from the sandbox. `gh` fails TLS verification inside it. `jest` needs `--no-watchman`. Database drivers ignore the proxy. Playwright may need `allowMachLookup` entries. ([troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting), [settings](https://code.claude.com/docs/en/settings-reference#sandbox-network-allowmachlookup))
- **[test]** Whether `factory/screenshot.py` (headless Google Chrome) works under Seatbelt. I found no doc that says it does. On Linux, Chromium inside the sandbox needs `--no-sandbox` ([troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting#chromium-or-rootless-podman-fails-inside-the-sandbox-on-linux)).
- **[test]** Whether a sandboxed command can read the Claude login from the Keychain. The docs only say the Keychain is not covered. Test with a dummy item, not the real token.

**Linux [doc]**: needs `bubblewrap` and `socat`; Ubuntu's AppArmor may need a profile. Localhost behaves differently: each command has its own loopback. ([setup](https://code.claude.com/docs/en/sandbox-setup))

## 2. Sandbox runtime (the same mechanism around the whole process)

- **[doc]** `srt claude` puts file tools, hooks and MCP servers inside the boundary too. It is a "beta research preview". Network is denied by default. **Reads are allowed everywhere by default**, so you must `denyRead` the home folder and re-allow what is needed. ([environments](https://code.claude.com/docs/en/sandbox-environments#sandbox-runtime), [README](https://github.com/anthropics/sandbox-runtime))
- **[doc]** It shares the host kernel, and the proxy trusts the client's hostname (domain fronting is possible). ([secure deployment](https://code.claude.com/docs/en/agent-sdk/secure-deployment))
- **[local]** It relies on `sandbox-exec` on macOS, which `man sandbox-exec` marks DEPRECATED. The Bash sandbox uses the same Seatbelt mechanism.
- **[doc]** Claude needs write access to `~/.claude`, `~/.claude.json` and `/private/tmp`, and network access to `api.anthropic.com`, `claude.ai` and `platform.claude.com` ([environments](https://code.claude.com/docs/en/sandbox-environments#set-up-and-launch-the-runtime)).
- **[test]** Whether Keychain login works inside it; whether it can be nested with the built-in sandbox on macOS (the README says macOS refuses a second profile for srt inside srt); Chrome, as above.

## 3. Containers

**What it blocks [doc]**: only mounted paths are visible; network limits are yours to add. The kernel is shared (with the host on Linux). ([secure deployment](https://code.claude.com/docs/en/agent-sdk/secure-deployment#containers)) On macOS the containers run inside a Linux VM **[inferred]**.

- The reference [dev container](https://code.claude.com/docs/en/devcontainer) has a default-deny firewall and persistent volumes. Its [`init-firewall.sh`](https://github.com/anthropics/claude-code/blob/main/.devcontainer/init-firewall.sh) still allows DNS and outbound SSH (port 22) to any address, plus GitHub's ranges, so it is not a tight exfiltration block **[doc: source code]**.
- `--dangerously-skip-permissions` is rejected as root; run as a non-root user **[doc]**.
- **Colima warning**: Colima's default is to mount `$HOME` into the VM **writable** ([default config](https://github.com/abiosoft/colima/blob/main/embedded/defaults/colima.yaml)) **[doc]**. A container still sees only its own mounts, but an escape or a careless `-v` reaches the whole home folder **[inferred]**. Restrict `mounts`.

**Authentication [doc]**
- On Linux the login is a plain file, `~/.claude/.credentials.json`. Alternatively `claude setup-token` gives a one-year token passed as `CLAUDE_CODE_OAUTH_TOKEN`. `--bare` mode reads neither. ([authentication](https://code.claude.com/docs/en/authentication), [headless](https://code.claude.com/docs/en/headless#start-faster-with-bare-mode))
- Either way it is inside the boundary. The dev container docs warn a malicious project can exfiltrate it.
- A host proxy can keep an **API key** out: point `ANTHROPIC_BASE_URL` at it ([secure deployment](https://code.claude.com/docs/en/agent-sdk/secure-deployment#the-proxy-pattern)). With a subscription, setting only the base URL keeps the claude.ai login active and sends its `Authorization` header from inside ([gateway](https://code.claude.com/docs/en/llm-gateway#subscriptions-and-gateways)). A proxy that injects a subscription token in place of a dummy one is **not documented [test]**, and see Terms below.
- **[inferred]** Adding the Bash sandbox inside the container could hide the credential file and token from shell commands. Unprivileged containers need `enableWeakerNestedSandbox`, which weakens it ([troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting#bubblewrap-fails-to-start-inside-a-container)).

**Tests and screenshots**
- Projects run on Linux arm64 here, so each project must declare its toolchain; macOS-only projects (Xcode) cannot run **[inferred]**.
- `screenshot.py` needs a Linux Chromium (`CHROME` env var) **[local]**. Running as root disables Chromium's sandbox; non-root needs a seccomp profile allowing user namespaces, and `--ipc=host` or similar avoids memory crashes ([Playwright Docker](https://playwright.dev/docs/docker)) **[doc]**. `screenshot.py` passes no `--no-sandbox` flag, so **[test]** it in the image.

**Linux [doc]**: carries over directly. On a Linux server, hardening such as `--cap-drop ALL`, `--network none` with a proxy socket, or gVisor is available ([secure deployment](https://code.claude.com/docs/en/agent-sdk/secure-deployment)).

## 4. Virtual machines

### 4a. Docker Sandboxes (`sbx`)
- **[doc]** MicroVM per sandbox with its own kernel and Docker engine; outbound TCP goes through a host proxy, default deny; UDP off, ICMP blocked. ([isolation](https://docs.docker.com/sandboxes/security/isolation/), [defaults](https://docs.docker.com/sandboxes/security/defaults/))
- **[doc]** Workspace is either read-write direct mount or `--clone` (host repo read-only, agent works on a private clone, you fetch). Clone mode still exposes untracked files such as `.env`. **SSH agent forwarding is on by default**; turn it off. ([isolation](https://docs.docker.com/sandboxes/security/isolation/))
- **[doc]** Claude subscription: run `/login` inside ([Claude Code page](https://docs.docker.com/sandboxes-cli/agents/claude-code/)). With managed OAuth sign-in the tokens stay on the host and the agent gets placeholders; a kit may instead request passthrough, which exposes them ([injection](https://docs.docker.com/sandboxes/credentials/injection/)).
- **[test]** That the Claude kit's `/login` really uses managed OAuth (look for the token inside the VM); unattended `claude -p`; using a `setup-token` token.
- **[doc]** The default command is `claude --dangerously-skip-permissions`. Host `~/.claude` is not used; project-level config is. Requires a Docker sign-in. macOS 14+ on Apple silicon; Linux Ubuntu 24.04+ with KVM. ([Claude Code page](https://docs.docker.com/sandboxes-cli/agents/claude-code/), [install](https://docs.docker.com/sandboxes-cli/install/), [get started](https://docs.docker.com/sandboxes/get-started/))
- Screenshots: needs a kit or template with Chromium **[test]**. Ports can be published to the host ([development](https://docs.docker.com/sandboxes-cli/workflows/development/)). Plan cost and terms for local use: not checked.
- A server or GitHub Actions runner needs KVM **[test]** on the chosen host.

### 4b. Your own VM
- **Lima [doc]**: built-in default mounts nothing, but the default template mounts the home folder **read-only** ([default.yaml](https://github.com/lima-vm/lima/blob/master/templates/default.yaml)). Read-only still exposes `~/.ssh`, so create with no home mount.
- **Apple `container` [doc]**: each Linux container is a lightweight VM; needs Apple silicon and macOS 26+ ([README](https://github.com/apple/container)). macOS only, though images are standard OCI ones.
- **macOS guest VM** (for example Tart): would keep a macOS toolchain but does not carry over to a Linux server **[inferred]**. Not researched further.
- Login, network limits, tests and screenshots are as for containers: nothing is hidden or filtered unless you build it.

## 5. Separate macOS user account

- Ordinary Unix permissions, no extra Claude feature. **[local]** `/Users/<you>` is `drwxr-x---` with group `staff`, and `staff` is the primary group here. **[inferred]** Another local account in `staff` can therefore read much of your home folder, including this repo's parents and `~/.config` (mode 755). `~/.ssh` and `~/.claude` are 700 and protected. Fix by tightening your home folder to mode 700, or with ACLs. **[test]** by logging in as the new user and listing.
- **Network is not restricted**, and loopback is shared with you. `pf` can filter by user (`man pf.conf`, "user") **[local]**; rules would be IP-based **[inferred]**.
- Authentication: the account needs its own login or `setup-token`; the agent can read it. With a locked Keychain (SSH or background use) Claude Code falls back to a `0600` file ([authentication](https://code.claude.com/docs/en/authentication#credential-management)) **[doc]**.
- A LaunchDaemon can run a job as that user (`UserName` in `man launchd.plist`) **[local]**. **[test]** headless Chrome from a user with no GUI session.
- Tests run natively. Linux has the same concept (a service user), but the macOS setup does not transfer **[inferred]**.

## 6. Claude Code cloud sessions

**[doc]** Anthropic-hosted VM with a default network allowlist; the GitHub token is held outside it; needs a subscription ([environments](https://code.claude.com/docs/en/sandbox-environments#cloud-sessions)). It does not run on your Mac or server, so it changes the design more than it confines it. Not researched further.

## Factory-specific points (apply to every option)

1. **Worktrees reach into the main repo.** Factory jobs are linked worktrees; `git add` writes into the main repository's `.git` ([git-worktree](https://git-scm.com/docs/git-worktree)) **[doc]**. A container or VM must mount it at matching paths, or the agent must work in a clone **[inferred]**.
2. **The host later runs git on what the agent touched.** `open_pr.py` commits and pushes on the host **[local]**. A writable `.git` lets the agent plant hooks or config that run there, outside confinement ([reference](https://code.claude.com/docs/en/sandbox-reference#git-data-written-inside-the-sandbox)) **[doc]**. Prefer a clone inside the box and fetch from it (as `sbx --clone` does).
3. **The dashboard is reachable from a same-host sandbox.** `dashboard.py` accepts POSTs from localhost with a fixed header `X-Factory: dashboard` **[local]**. An agent that can reach host loopback (Bash sandbox with `allowLocalBinding`, srt likewise, separate user) could approve its own job or start a rework **[inferred; test]**.
4. **Do not screenshot on the host.** `screenshot.py` accepts `file://` URLs **[local]**; if the orchestrator ran it outside the box on the agent's behalf, any host file could be captured into the PR **[inferred]**.
5. **Keep GitHub outside.** Publishing already runs outside the agents, so no option needs a GitHub credential inside **[local]**. Private package registries would be the exception.
6. **Prompts assume factory paths.** Agents write to `factory/jobs/<id>/` as well as the worktree, so that folder must be mounted writable **[local]**.
7. **Allowed hosts remain exits.** Any option with network access can send out what the agent can read ([environments](https://code.claude.com/docs/en/sandbox-environments)) **[doc]**.

## Terms (for ticket 01)

Anthropic's [legal page](https://code.claude.com/docs/en/legal-and-compliance) says OAuth is for "ordinary use of Claude Code and other native Anthropic applications", that developers building products, including with the Agent SDK, should use API keys and may not "intermediate Claude.ai credentials", and that an end user may sign in to the unmodified binary with their own subscription. Running the unmodified `claude` in your own container looks like the latter **[inferred]**; a self-built token-injecting proxy is the doubtful case.

## Experiments to run next (ticket 12)

1. `sbx` with Claude subscription: is any token readable inside; does `claude -p` run unattended?
2. Plain container with `setup-token`: run one factory job, including `git add` in a clone and a Chromium screenshot as non-root.
3. Bash sandbox / srt on macOS: Chrome screenshot, localhost dev server, dummy Keychain item read, access to the dashboard port.
4. The chosen option on an Ubuntu host or GitHub runner (KVM, AppArmor).

## Short reading (not a decision)

Only a container or VM boundary meets "no access to the engineer's files, SSH keys or GitHub login" and carries to Linux **[inferred]**. Between them: Docker Sandboxes is the one option documented to keep the subscription token outside; a plain container is simpler and most portable but puts the token inside with the agent.
