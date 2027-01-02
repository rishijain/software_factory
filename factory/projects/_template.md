# Project facts: <project> (every factory agent reads this first)

> TEMPLATE: copy to `factory/projects/<project>.md` and fill in (`/factory init <project>` does this).
> The project is its own git repo, registered in `factory/projects.json`. Paths below are relative to the repo root.

**App:** <what the app is, stack and versions>

**Layout:** <main source directories>

**Front end:** <framework, conventions, accessibility needs>

**Tests:** <framework, how to run targeted tests, what to skip>

```sh
# run from the project root, inside the sandbox
<test command for targeted paths>
<lint command for changed files>
```

**Not run:** <tests that need a real key or secret, so are skipped in a sandbox; `none` if there are none>

**Screenshots:** <how to run the app on a given port `<port>` and stop it again, and its URL; or the
static file to open. `none` for a project with no UI>

**Conventions:** <style guide, small focused changes, reuse existing code, no secrets>

## Review focus (reviewers read their own section; leave a section out if it doesn't apply)

**Review focus: security:** <authorization mechanism and where it must be called, auth, sensitive data
in this app, upload handling, security scanner command>

**Review focus: code:** <framework idioms, performance pitfalls to flag, test expectations>

**Review focus: UI:** <design system / CSS framework and version, deprecated classes to reject,
shared components and where they live, responsive rules. Write `none` for a backend-only repo>

**Review focus: UX:** <accessibility target, copy and tone, i18n rules, error-state conventions>

## Human-review triggers
Always escalate to a human when a job touches: <e.g. billing/payroll logic, permissions, PII, infra config>.
