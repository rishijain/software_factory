# Subscription or API key

Label: wayfinder:grilling
Status: resolved
Blocked by: 01

## Question

Given that the terms don't clearly permit a self-written orchestrator on a subscription, does the first version run on the engineer's subscription (accepting that), on an API key, or with either by configuration? Which plan is the engineer on (this changes which terms apply and whether monthly API credits are included)? Should Anthropic be asked first?

## Answer

Agreed with the engineer.

- **Credential:** both a subscription and an API key are supported, chosen by one setting. The default is the subscription (the engineer is on Pro, which has no monthly API credits).
- **Accepted risk:** Anthropic documents subscription tokens for its own GitHub Action, but no page read says a self-written orchestrator is permitted or forbidden. The engineer accepts that and will not ask Anthropic.
- **Condition:** this rests on the engineer's own work only, on the unmodified `claude` program. Only the engineer puts work in the queue. If anyone else can trigger runs or they are for others, use an API key.

## Comments

From "How agents are confined": agents must not be able to read the credential. `sbx` is documented to keep a subscription token outside the sandbox (untested).

Grilling so far (2026-12-31): the engineer is on Pro, will not ask Anthropic, and is the only one who will put work in the queue. Credential choice still open.

Checked at the engineer's request: the [Claude Code GitHub Actions docs](https://code.claude.com/docs/en/github-actions) document a subscription token (`claude setup-token`, `CLAUDE_CODE_OAUTH_TOKEN`) on Pro, Max, Ultra, Team and Enterprise, including scheduled runs. No page read states that a self-written orchestrator is permitted or forbidden.
