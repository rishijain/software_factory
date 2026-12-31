# Prove a Rails project runs from a saved template

Label: wayfinder:task
Status: resolved
Assignee: rishijain
Blocked by: 15

## Question

Build the base image and a template for one real Rails app, and show a sandbox made from it can run that app's tests and take a screenshot. The engineer names the repo.

Check:

- `sbx template save` keeps the installed Ruby, gems and Postgres data setup, and no credential or wider network rule comes with it.
- The Ruby version and native gems install on arm64, and which hosts that needs.
- Tests, including browser tests with Chromium, and a screenshot work with only the job's hosts allowed.
- Adding a gem during a job installs with only the job's hosts allowed.
- The app boots without its real `master.key` or credentials.
- How long the build takes and how much disk a template uses.

## Answer

Tested 2026-12-31 on Apple silicon, `sbx` 0.57.0, with `invoicemanagement` (Rails 8.1, Ruby 3.4.13, Postgres). **A Rails app runs its tests and takes a screenshot from a saved template, with only Claude reachable.** Four things needed fixing or deciding.

Scripts and the screenshot: [assets/16](../assets/16/) (`build.sh` builds both templates from nothing; `browser_check.sh` then `job_check.sh` run inside a job sandbox).

### Passed

- `sbx template save` keeps Ruby, gems, system packages and the Postgres setup. The build sandbox's network rules do not come with it: a job sandbox had only its own, and the build hosts returned 403. No token is in the sandbox, only the placeholder.
- Ruby compiles and all 136 gems install on arm64.
- 25 tests, rubocop, `importmap audit`, a headless Chromium screenshot and a browser test (throwaway, the app has none) work with only `api.anthropic.com` allowed.
- The app boots with no `.env` and no `master.key` (this repo has no encrypted credentials, so that case is untested).
- `bundle add` of a gem with a native extension takes 14s with `rubygems.org` and `index.rubygems.org` allowed.

### Cost

| | Build | Disk |
| --- | --- | --- |
| Base template | 102s | 4.8 GB (2.8 GB of it Docker's image) |
| Project template | 113s | 0.6 GB on top |
| Job sandbox | 6s to create | about 0.2 GB |

### Hosts

| Build | Hosts |
| --- | --- |
| Base | `ports.ubuntu.com:80`, `github.com:443`, `storage.googleapis.com:443` |
| Project | `ports.ubuntu.com:80`, `cache.ruby-lang.org:443`, `rubygems.org:443`, `index.rubygems.org:443` |

### Carry into the spec

- **Browsers:** Ubuntu's Chromium is a snap and does not work. Use Chrome for Testing (official arm64 build) with its matching driver, in the base image.
- **Pin Chrome 157.** On 158 and 159, Capybara 3.40 fails every system test during cleanup (`* is not a valid URL`); 155 to 157 pass. This is not caused by the sandbox.
- `selenium-webdriver` ships no arm64 Linux `selenium-manager`. The base image holds a stand-in and sets `SE_MANAGER_PATH` in `/etc/sandbox-persistent.sh`.
- Postgres must be started in every new or restarted sandbox: a template saves disk only.
- `bundler-audit` downloads its advisory list from GitHub, so the base image clones it. It is as fresh as the last build.
- This app's `bin/brakeman` adds `--ensure-latest`, which crashes unless `rubygems.org` is reachable. A Rails project's job hosts should include it and `index.rubygems.org`.
- A project needs system packages (here ImageMagick, libvips, libheif). Setup commands run as root cover this.
- `sbx template save` prompts if the sandbox is running: stop it first and pass `--no-input`. `sbx template rm` needs `--force` without a terminal.
- Give the project build only `Gemfile`, `Gemfile.lock` and `.ruby-version`. A `--clone` sandbox saved as a template would likely carry the code (not tried).
- The token secret from the earlier test is global, so build sandboxes also see its placeholder. It is unusable there only because `api.anthropic.com` is not allowed. Scope it to each job sandbox (`--sandbox`).
- Claude Code is whatever `docker/sandbox-templates:claude-code` ships (2.1.306 today). Nothing here pins it.

### Found in the app, not the sandbox

- `bundler-audit` and `brakeman` exit non-zero on the current code, and the `scan_ruby` job is failing on `main` on GitHub. See [When checks already fail on the base branch](17-failing-base-branch.md).
- `bin/rails db:test:prepare test`, the command CI runs, prints `bin/rails aborted!` (database in use) and still exits 0. Do not judge a run by its text alone, or trust exit 0 as proof every step ran cleanly.

### Not tested

A Claude call from this template; a template rebuild triggered by a lockfile change; three job sandboxes at once.
