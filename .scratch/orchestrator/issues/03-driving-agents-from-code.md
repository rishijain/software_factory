# Ways to drive Claude agents from code

Label: wayfinder:research
Status: resolved
Blocked by: 

## Question

How can a program run the factory's agents (Claude Agent SDK, headless claude -p)? Compare: loading the agent files, running four reviewers in parallel, resuming the builder across rounds, getting machine-readable verdicts, detecting usage limits and failures, subscription authentication, and confinement hooks.

## Answer

Both the Agent SDK and `claude -p` can do it. Code can run one top-level session per agent, which keeps parallel reviewers, builder resume, JSON-schema verdicts and limit detection in code. The research suggests the Python SDK; the choice belongs to ticket 05. `--bare` ignores the subscription login, and hooks fail open unless set to block, so hooks are not a confinement boundary. Nothing was run against a model.

Findings: [research](../research/03-driving-agents-from-code.md)
