# What a project declares to run confined

Label: wayfinder:grilling
Status: resolved
Assignee: rishijain
Blocked by: 04

## Question

What must each project declare so its tests and screenshots run inside a sandbox (toolchain, services such as Postgres and Redis, package registries, approved sites, made-up settings in place of `.env`)? Where is it kept, how does the engineer approve the repo scout's proposal, and what is approved for every project by default?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **Stack:** the first version targets Rails. The shared base image holds Ruby tooling, Postgres, Node, Chromium (for screenshots and browser tests) and a pinned Claude Code. Redis, SQLite and MySQL wait until a project needs them.
- **Template:** each project gets a saved template on top of the base, with its Ruby version (from `.ruby-version`) and gems. It is rebuilt when the setup commands or lockfiles change. Jobs install only what's missing.
- **Building a template:** no agent and no Claude credential inside, built from the base branch only, with its own wider list of allowed hosts. A job branch's `Gemfile` is never installed with that access.
- **Declaration:** `factory/projects/<project>.toml` holds what the orchestrator enforces (setup commands, services, allowed hosts for setup and for jobs, made-up environment values). `<project>.md` stays prose for agents. Agents can edit neither.
- **Default network:** only `api.anthropic.com`. Every registry and site is listed per project.
- **Secrets:** made-up values only. Tests needing a real key are skipped and listed as not run.
- **Repo scout:** `/factory init` keeps its name, but the scout runs in a sandbox: first it reads and proposes, then it verifies commands after approval.
- **Approval:** the engineer approves the `.toml` and what CI workflows expose to `factory/` branches on the dashboard. The orchestrator stores exactly what was approved.
- **Stale approval:** after a `.toml` change, new jobs wait for approval and running ones keep the approved version. After a CI workflow change, jobs carry on but stop before pushing, in `needs-human`.
- **Template build fails:** only that project is held. Its queue lines stay unstarted, the engineer is notified, the dashboard shows the log, and its work starts once fixed.

## Comments

From "Pull requests, tracks and CI rework": the repo scout also reports what a project's CI workflows expose to `factory/` branches (secrets, token permissions), and the engineer approves the project once. Settle where that approval is kept and what happens when the workflows change.

From [Prove a confined agent runs](12-prove-confined-run.md): settle what is baked into the sandbox image and what each project installs at run time. Chromium installed at run time needed an Ubuntu override and `storage.googleapis.com`. Deny-all allows nothing, so every registry must be listed.
