# Language and how agents are called

Label: wayfinder:grilling
Status: resolved
Blocked by: 01, 03

## Question

What is the orchestrator written in, and how does it call agents? Which models do the agents run on?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **Language:** Python.
- **Calling agents (provisional):** `claude -p` through `sbx exec`, one session per agent. [The confined-run test](12-prove-confined-run.md) tests it; reopen this if it fails.
- **Models:** all agents stay on `sonnet`, set per agent in the agent files.

Carry into the spec: keep all agent calling in one part of the code, so the method can be swapped, and pin the Claude Code version in the sandbox (the docs say `-p` defaults will change).

Set aside: the Agent SDK, either on the Mac (it starts Claude as a local process, so it would need a wrapper to reach into the sandbox) or inside the sandbox (our own code in a box assumed hostile).

## Comments

From [Prove a confined agent runs](12-prove-confined-run.md): `claude -p` through `sbx exec` works and is no longer provisional.
