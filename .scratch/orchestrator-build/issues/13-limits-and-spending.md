# 13: Usage limits and spending caps

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** When a limit is reached the factory waits and resumes by itself, and with an API key it never spends past the engineer's caps.

**Blocked by:** 05 (A job runs in real sandboxes with real agents); 06 (Review rounds and the engineer's decisions)

**Status:** resolved

- [x] A usage limit, weekly included, saves unfinished work, removes sandboxes and resumes after the reset; publishing and CI watching carry on once built
- [x] After a `rate_limit_event` warning no new jobs start until the reset
- [x] The dashboard shows the limit wait and until when
- [x] It never moves to paid usage or switches credential
- [x] With `api_key`, `start` requires a daily limit; reaching it waits until the next day or a raised limit; a run that hits its own cap goes to `needs-human` with no retry
- [x] What a real limit ending a run looks like is recorded; until observed, it is covered by fakes. The API key path may remain untested against the real API

## Answer

Built 2027-01-01. Tested with fake agents and sandboxes and with made-up run output. Nothing was tried against a
real limit or a real API key, and the dashboard banner was not looked at in a browser.

- **What a real limit ending a run looks like has still not been seen.** A run is taken to have ended on one if it
  failed with a `rejected` `rate_limit_event`, or its error says "hit your ... limit". Any such run, or a failed
  run with status 429, is added to `factory/limit-runs.jsonl`. A limit in another shape would fail the step twice
  and go to `needs-human`, with its output in the job's `logs/`.
- A run that started on paid usage (`isUsingOverage`) starts a limit wait. It is only known once that run ends, so
  the engineer should still keep usage credits off.
- `limits.json` keeps the wait across restarts. Delete it to end a wait by hand.
- With an API key, each run's cap is also never more than what is left of the day, shared between runs at once.
  A run that does not report its cost (cut off by a time limit or a stop) counts as its whole cap, so the
  factory may stop before the real spend reaches the limit. A changed `daily_usd_limit` is read without a restart.
- Not checked with a real key: whether a resumed session's reported cost includes its earlier runs. If it does,
  spending is over-counted.
