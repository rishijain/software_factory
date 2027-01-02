# A research agent in the factory

Label: wayfinder:map

## Destination

An agreed spec, ready to build, for research jobs in the orchestrator, focused on learning: a topic ("teach me evals"), a YouTube channel or video, or a Twitter thread.

## Notes

- Sources of truth: this map, `.scratch/orchestrator/spec.md`, `README.md`, `.claude/`, `factory/`. Vocabulary: `GLOSSARY.md` (Job, Code job, Research job, Research project).
- Plan only; building comes after this map.
- Grilling tickets: use the `grilling` and `domain-modeling` skills.
- Research findings go in `research/` here, as the orchestrator map did.

Settled while charting:

- A research job is a second kind of job in the orchestrator, queued as `- [ ] [research] <request>` (a long one can be an issue file). `backlog.md` is still never read.
- One research project, `research`, with a public GitHub repo and one folder per topic. Nothing critical goes in it or in requests.
- A result is Markdown, in a shape the agent picks for the request, delivered as a pull request that the engineer merges. No issues for results.
- Steps: questions, then research and write, then check, then at most one fix, then ready. No approver, no code reviewers.
- The job waits in `needs-human` once, at the start, only if the answers would change the result. It shows the questions, each with the answer it would assume, and a short outline; one approval settles both.
- After that it asks nothing. Anything the checker still disputes after the fix is listed at the top of the result.
- Follow-ups are notes on the job in the dashboard: new commits on the open pull request, or a new one once merged.
- Every agent in a research job may reach any website; no agent in a code job gains access. Research agents may read earlier merged research.
- Free and public sources only, never the engineer's logins or paid services. What can't be read is said so; the engineer can paste it into an issue file.

## Decisions so far

<!-- one line per closed ticket -->

- [Giving only research sandboxes the web](issues/02-web-for-research-sandboxes.md): possible per sandbox by the docs, but the Mac and home network need explicit deny rules and SSH needs closing off; untested.
- [Reading YouTube and X without a login](issues/01-reading-youtube-and-x.md): YouTube works with `yt-dlp`; X threads only through a third party; both sites forbid automated access; untested in a sandbox.

## Not yet specified

- The agents themselves: how many, their prompts and models (follows the questions stop, the result shape and the checker).
- How long a research job may run and how much usage it may take beside code jobs.
- What the dashboard shows for a research job: questions form, reading the result, disputes.
- Proving a research run works in a real sandbox (follows the web access findings).
- Writing and agreeing the spec.

## Out of scope

- Building the research agent: it follows the spec.
- Research for decisions, such as real estate in Pune, and slide decks: later versions. The design shouldn't block them.
