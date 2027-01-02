# Can unattended runs use the Claude subscription

Label: wayfinder:research
Status: resolved
Blocked by: 

## Question

Do Anthropic's terms and the subscription's limits allow an unattended program on the engineer's own Mac to run several agents at once? Which credential does such a program use, how do usage limits show up to it, and what changes with an API key or a V2 server / GitHub Actions host?

## Answer

Unattended `claude -p` and Agent SDK runs on a subscription are documented and draw on plan limits, and no cap on concurrent sessions was found. But the Consumer Terms bar automated access except by API key or where Anthropic explicitly permits it, and no page says a self-written orchestrator is permitted. Only an API key is unambiguous. The choice is now its own ticket, "Subscription or API key".

Findings: [research](../research/01-plan-terms-and-limits.md)
