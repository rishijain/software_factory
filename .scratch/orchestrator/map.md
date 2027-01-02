# A self-running factory orchestrator

Label: wayfinder:map

## Destination

An agreed spec, ready to build, for a long-running program on the engineer's Mac that picks up work from `factory/queue.md` and runs each job to its end without anyone starting it. Risky assumptions in the spec are tested first.

## Notes

- **Do not read or use `docs/` or `orchestrator/`.** The engineer asked for a fresh start: nothing in them is decided. This applies to research subagents too.
- Sources of truth: the request, this map, and how the factory works today (`README.md`, `.claude/`, `factory/`). Vocabulary: `GLOSSARY.md`.
- Plan only; building comes after this map.
- Grilling tickets: use the `grilling` and `domain-modeling` skills.

Settled while charting:

- Intake is a local file first (`factory/queue.md`, see "When a backlog item is picked up"); GitHub issues must be addable later.
- Runs on the Mac now; V2 is a server or GitHub Actions.
- Serves every registered project, 3 jobs at once by default (configurable).
- Replaces `/factory next` and `/factory <project> <feature>`; `/factory init` stays a Claude Code command.
- Ordinary code decides each step; Claude only does each agent's work.
- Agents are confined: no access to the engineer's files, SSH keys or GitHub login.
- Keeps today's behaviour: subtasks sharing a branch and PR, automatic PRs, automatic rework on CI failure, and approve / reject / request changes on the dashboard.

## Decisions so far

<!-- one line per closed ticket -->

- [Ways to drive Claude agents from code](issues/03-driving-agents-from-code.md): the Agent SDK or `claude -p` both work, with one session per agent so code keeps control; untested.
- [Can unattended runs use the Claude subscription](issues/01-plan-terms-and-limits.md): documented and it works, but the terms don't clearly permit it; only an API key is unambiguous.
- [Ways to confine an agent on a Mac](issues/02-confinement-options.md): Claude Code's own sandbox isn't enough; a container or VM is needed, and where the subscription token sits differs between them. Untested.
- [How agents are confined](issues/04-choose-confinement.md): every agent and test runs in a Docker Sandbox with a closed network and its own clone, assuming agents may be hostile.
- [Language and how agents are called](issues/05-stack-and-agent-calls.md): Python, agents on `sonnet`, called with `claude -p` through `sbx exec`.
- [The life of a job](issues/06-job-lifecycle.md): only the orchestrator writes job state; a failed step is retried once, then waits for the engineer; restarts resume by themselves; a job that stops running gives up its slot and sandbox.
- [When a backlog item is picked up](issues/07-pickup-rules.md): the engineer moves lines from the backlog into `factory/queue.md`, and each unchecked line there becomes a job when a slot is free.
- [Subscription or API key](issues/14-subscription-or-api-key.md): both, chosen by a setting, defaulting to the Pro subscription; only the engineer queues work.
- [Usage limits and spending caps](issues/10-limits-and-budget.md): the factory waits out a limit and resumes itself; 3 jobs stay the default; it never moves to paid usage on its own; an API key needs a daily dollar limit.
- [Controlling and watching the orchestrator](issues/08-control-and-visibility.md): started by hand and self-restarting, one program with the dashboard, where all job decisions are made; alerts are Mac notifications.
- [Pull requests, tracks and CI rework under the orchestrator](issues/09-publishing-and-ci.md): the orchestrator alone publishes and watches CI, from its own clones; pushing stays automatic; a track merged early carries on in a new PR.
- [Room for GitHub issues and a V2 host](issues/11-room-for-later.md): work sources are kept separate from job running; only a Linux server is prepared for, GitHub Actions is left for later; only labels the engineer added would trigger jobs.
- [Prove a confined agent runs on the chosen credential](issues/12-prove-confined-run.md): it works on the subscription, but only with a `setup-token` token in a plain sandbox; `/login` exposed the whole account; API key untested.
- [What a project declares to run confined](issues/15-project-declarations.md): Rails first; a saved template per project, built without any agent; an engineer-approved `.toml` lists what each project may reach, and only Claude is open by default.
- [Prove a Rails project runs from a saved template](issues/16-prove-rails-template.md): it works with only Claude reachable; Chrome must be pinned at 157, and Rails job hosts should include RubyGems.
- [When checks already fail on the base branch](issues/17-failing-base-branch.md): a job fixes only checks that were green on its base commit; red ones are named to the engineer and jobs carry on.
- [Prove three jobs run at once from the Rails template](issues/18-prove-three-at-once.md): it works on the subscription; each sandbox needs a memory limit and shared skills turned off.
- [Write and agree the spec](issues/13-agree-spec.md): [the spec](spec.md) is agreed and ready to build; its untested assumptions are checked during the build.

## Not yet specified

## Out of scope

- Building the orchestrator: it follows the spec.
- Detailed design of GitHub issue intake: a later effort. This one only leaves room for it.
- Detailed design of the server or GitHub Actions host (V2): same.
- Phone alerts: left for V2.
- Acting on a red base branch, such as suggesting or queuing a fix job: left for V2 (raised in [When checks already fail on the base branch](issues/17-failing-base-branch.md)).
