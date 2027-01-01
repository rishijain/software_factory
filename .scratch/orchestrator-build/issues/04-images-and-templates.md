# 04: Base image and project templates

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** Given a project with a hand-written `<p>.toml`, the orchestrator builds the shared base image and that project's template, from which a new sandbox can run the project's tests. A failed build holds only that project and shows its log on the dashboard.

**Blocked by:** 02 (One queue line becomes a ready job, with fakes); 03 (Dashboard served by the orchestrator)

**Status:** resolved

- [x] The base image has what the spec lists, with Chrome and Claude Code pinned
- [x] The template is built from the base branch, from `Gemfile`, `Gemfile.lock` and `.ruby-version` alone, with no agent or credential
- [x] It is rebuilt when setup commands or lockfiles change
- [x] A failed build holds that project and the dashboard shows the log; other projects carry on
- [x] A real-sandbox test without Claude calls, run on request, runs a Rails project's tests with Postgres started

## Answer

Built 2027-01-01. The real-sandbox test passed with `invoicemanagement`: base and template built from nothing,
25 tests with 0 failures in a new sandbox with Postgres started, 661s in all. Claude Code is pinned at 2.1.306,
the version ticket 01 checked. `db:test:prepare` still prints `PG::ObjectInUse` in that app, as ticket 01 saw.

Left for later tickets:

- **05:** `start` still runs only with fakes, so today a template is built with `orchestrator build <project>`.
  Pass `build_templates(home)` to `build_runner` for real runs, and create sandboxes from `job["template"]`.
  The build also relies on `sbx` denying by default, which `start` is to check.
- **08:** building a template removes that project's older ones. With several jobs at once, one that a running
  job still uses must be kept. A build also blocks the orchestrator's loop.
- **15:** nothing notifies the engineer of a held project yet.
