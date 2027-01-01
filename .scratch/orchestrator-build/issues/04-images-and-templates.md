# 04: Base image and project templates

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** Given a project with a hand-written `<p>.toml`, the orchestrator builds the shared base image and that project's template, from which a new sandbox can run the project's tests. A failed build holds only that project and shows its log on the dashboard.

**Blocked by:** 02 (One queue line becomes a ready job, with fakes); 03 (Dashboard served by the orchestrator)

**Status:** ready-for-agent

- [ ] The base image has what the spec lists, with Chrome and Claude Code pinned
- [ ] The template is built from the base branch, from `Gemfile`, `Gemfile.lock` and `.ruby-version` alone, with no agent or credential
- [ ] It is rebuilt when setup commands or lockfiles change
- [ ] A failed build holds that project and the dashboard shows the log; other projects carry on
- [ ] A real-sandbox test without Claude calls, run on request, runs a Rails project's tests with Postgres started
