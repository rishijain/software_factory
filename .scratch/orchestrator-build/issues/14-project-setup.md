# 14: Project setup and project approval

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** `/factory init <project> <path>` has a sandboxed scout propose the declaration and project notes; the engineer approves them, with what CI exposes, on the dashboard.

**Blocked by:** 03 (Dashboard served by the orchestrator); 05 (A job runs in real sandboxes with real agents)

**Status:** ready-for-agent

- [ ] The scout runs in a sandbox and proposes `<p>.toml` and `<p>.md`; after approval the commands are verified
- [ ] What CI workflows expose to `factory/` branches is reported, including deploy or production secrets
- [ ] Exactly what was approved is stored and used
- [ ] After a `.toml` change new jobs wait and running ones keep the approved version; after a CI workflow change jobs stop before pushing and can be retried once approved again
- [ ] Tests needing a real key are skipped and listed as not run
