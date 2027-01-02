# Usage limits and spending caps

Label: wayfinder:grilling
Status: resolved
Blocked by: 01, 06

## Question

What does the orchestrator do when it hits a usage limit, and what caps stop it from using up the plan the engineer also works on?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **On a usage limit:** the whole factory waits for the reset, then carries on by itself, weekly limits included. It starts no agents, saves unfinished work and removes sandboxes. It is not a failure and doesn't count toward "interrupted twice". The dashboard shows why it is waiting and until when.
- **Jobs at once:** 3 by default on both credentials, configurable. Starting at 1 on the subscription was recommended; the engineer will lower it if limits are hit often.
- **The engineer's own share:** after Claude warns a limit is close, no new jobs start until it resets; running jobs finish. No fixed job cap.
- **Extra spending:** never automatic. No switch to the API key on a limit; the engineer keeps usage credits off.
- **API key caps:** it won't run without a daily dollar limit set by the engineer. Reaching it works like a usage limit, resuming the next day or when the engineer raises it. Each agent run is also capped; a run that hits its cap sends the job to `needs-human` with no automatic retry. A spend limit in the Claude Console backs these up, since Claude Code's cost figure is an estimate.

Looked up: the docs don't promise unattended `claude -p` runs a usage percentage or an early warning, and suggest a `setup-token` token gets no usage report by default. A limit that ends a run is reported. If no warning arrives, the job count and the dashboard's pause are the only protection for the engineer's share.

## Comments

From "Subscription or API key": the default is a Pro subscription, whose five-hour and weekly limits are shared with the engineer's own work. Check that the default of 3 jobs at once still makes sense. An API key can be chosen instead, so caps need to cover per-token spend too.

From [Prove a confined agent runs](12-prove-confined-run.md): with a `setup-token` token, `rate_limit_event` does report utilization and reset times, so the early warning is available. The text of a limit that ends a run is still unseen.
