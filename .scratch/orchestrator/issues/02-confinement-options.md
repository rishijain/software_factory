# Ways to confine an agent on a Mac

Label: wayfinder:research
Status: resolved
Blocked by: 

## Question

What can confine an agent's shell commands on macOS (Claude Code's own sandbox, containers, a VM, a separate user account)? For each: what it blocks, whether the agent can still authenticate to Claude without exposing the credential, whether project tests and UI screenshots still work, and whether it carries over to a Linux server.

## Answer

Claude Code's Bash sandbox covers shell commands only and Anthropic says it is not a security boundary. By the research's inference, only a container or VM gives "no engineer files, SSH keys or GitHub login" and carries to Linux. Docker Sandboxes is the one option documented to keep the subscription token outside the box; a plain container holds it inside. Nothing was tried.

Findings: [research](../research/02-confinement-options.md)
