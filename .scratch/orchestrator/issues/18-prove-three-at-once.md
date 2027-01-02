# Prove three jobs run at once from the Rails template

Label: wayfinder:task
Status: resolved
Assignee: rishijain
Blocked by: 

## Question

Run three sandboxes at once from the `invoicemanagement` template, each making a real Claude call on the subscription and running the tests, with only Claude reachable. The default of 3 jobs depends on it, and no Claude call has been made from that template.

## Answer

Tested 2027-01-01 on the engineer's Mac (10 CPUs, 24 GB), `sbx` 0.57.0, templates from [the template test](16-prove-rails-template.md). **Three jobs ran at once on the subscription with only `api.anthropic.com` allowed.**

Script: [assets/18/run.sh](../assets/18/run.sh), started three times in parallel against one clone of `invoicemanagement` at `5e33936`.

- Each sandbox was created in 9s and finished in 27s, including the Claude call.
- In each, `claude -p` on `sonnet` ran the tests (25 runs, 0 failures) and rubocop (0 offenses) and returned them as structured data. No permission denials, no MCP servers.
- Claude's usage report went from 7% to 8% of the five-hour window; the weekly window stayed at 3%. Each call's estimated cost was $0.04.
- Free memory read 47% once while all three ran (63% shortly before).

### Carry into the spec

- **Set `-m` on every sandbox.** The default is half the Mac's memory, 12 GB each here, more than the Mac has across three. 6 GB was used.
- **Pass `--skills off`.** By default `sbx` links its shared skills store into the sandbox.
- Claude Code in the template is still 2.1.306: pinning it remains to be built.

### Not tested

Three builders doing real work for a long time; memory at peak; browser tests in three sandboxes at once; whether 3 jobs stay within Pro limits.
