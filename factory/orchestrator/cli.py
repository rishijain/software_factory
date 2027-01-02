"""The commands, and putting the parts together."""
import argparse
import logging
import os
import shlex
import threading
import time
from pathlib import Path

import agents
import alerts
import approvals
import dashboard
import fakes
import github
import host
import jobs
import limits
import onboarding
import publishing
import sandboxes
import sbx
import settings
import source
import templates
import tracks

log = logging.getLogger("orchestrator")


WATCH_SECONDS = 30  # how often published work is checked for a merge


def build_runner(home, agents, sandboxes, templates=None, github=None, approve=False,
                 notify=None):
    """`approve`: projects need the engineer's approval, as they do whenever agents are real.
    `notify(title, message)`: how the engineer is told things."""
    loaded = settings.load(home)
    publisher = publishing.Publisher(home, github)
    return jobs.Runner(home, loaded, source.QueueSource(home), agents, sandboxes, publisher, templates=templates,
                       approvals=approvals.Approvals(home, publisher) if approve else None,
                       limits=getattr(agents, "limits", None) or limits.Limits(home, loaded),
                       alerts=alerts.Alerts(notify))


def build_templates(home):
    return templates.Templates(home, publishing.Publisher(home), sbx.Sbx(),
                               settings.load(home).sandbox_memory)


def real_runner(home, notify=None):
    loaded = settings.load(home)
    return build_runner(home, agents.RealAgents(home, loaded),
                        sandboxes.SbxSandboxes(home, sbx.Sbx(), loaded.sandbox_memory),
                        templates=build_templates(home), github=github.GitHub(), approve=True,
                        notify=notify)


def refusal(home, commands):
    """Why real agents must not be started, or None."""
    loaded = settings.load(home)
    if loaded.credential == "api_key" and not (loaded.daily_usd_limit and loaded.run_usd_limit):
        return "With an API key, set daily_usd_limit and run_usd_limit in factory/config.json."
    try:
        allowed = commands.hosts_allowed_by_default()
        variable = agents.CREDENTIALS[loaded.credential]
        saved = commands.has_secret(variable, sandboxes.CLAUDE_HOST)
    except sbx.SbxError as error:
        return f"Can't check sbx: {error}"
    if allowed:
        return (f"sbx allows every sandbox to reach {', '.join(allowed[:5])}. Nothing may be allowed by default: "
                "run `sbx policy reset`, then `sbx policy init deny-all`.")
    if not saved:
        made = "the token from `claude setup-token`" if loaded.credential == "subscription" else "your API key"
        return (f"No credential is saved. Save {made} once, yourself:\n"
                f"sbx secret set-custom -g --host {sandboxes.CLAUDE_HOST} --env {variable} --value-stdin")
    return None


def build(home, project):
    """Build one project's template now, to try out its declaration."""
    if project not in source.projects(home):
        print(f"unknown project {project!r}: register it in factory/projects.json")
        return 1
    builder = build_templates(home)
    builder.forget_failures()
    print(f"building; follow it with: tail -f {shlex.quote(str(builder.folder / f'{project}.log'))}", flush=True)
    try:
        print(f"ready: {builder.ensure(project)}")
    except templates.Held as held:
        print(f"failed: {held}\nlog: {builder.folder / f'{project}.log'}")
        return 1
    return 0


def init(home, project, path):
    """Register a project and have the scout, in a sandbox, propose what the engineer then approves."""
    why = refusal(home, sbx.Sbx())
    if why:
        print(why)
        return 1
    runner = real_runner(home)
    waiting = runner.limits.waiting()
    if waiting:
        print(f"Wait until {limits.clock(waiting[1])}: {waiting[0]}")
        return 1
    print(f"the scout is reading {project}; this can take a while (longer the first time, as the base image "
          "is built)", flush=True)
    try:
        found = onboarding.propose(home, project, path, runner.agents, runner.sandboxes, runner.publisher,
                                   runner.approvals, base_template=runner.templates.base)
    except limits.LimitReached:
        print("a usage or spending limit was reached: run it again after it resets")
        return 1
    except Exception as error:
        print(f"failed: {error}")
        return 1
    proposal = runner.approvals.proposal(project)
    facts = found["facts"]
    print(f"wrote factory/projects/{project}.md and {project}.toml")
    print(f"base branch: {facts['base_branch']}; GitHub: {facts.get('github') or 'none'}")
    for title, lines in (("unknown, for you to fill in", found["unknowns"]),
                         ("tests not run, as they need a real key", found["not_run"]),
                         ("what CI exposes", proposal["exposure"])):
        if lines:
            print(f"{title}:\n" + "".join(f"  {line}\n" for line in lines), end="")
    if proposal["lapsed"]:
        where = dashboard.url(runner.settings.dashboard_port)
        print(f"approve it on the dashboard ({where}; `start` the orchestrator if it isn't running). "
              "Its commands are verified after that.")
    return 0


def watch(runner):
    while True:
        try:
            runner.watch()
        except Exception:
            log.exception("could not check on published work")
        time.sleep(WATCH_SECONDS)


def keep_awake(runner):
    awake = host.KeepAwake()
    while True:
        awake.set(bool(runner.running()))
        time.sleep(1)


def serve(home, fake):
    """The worker: give slots to jobs until told to stop. `run` supervises it."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    supervisor = os.getppid()
    with host.working(home) as crashed:
        build_templates(home).forget_failures()  # a start is a chance to try failed builds again
        # with fakes there is nothing worth telling anyone about, or staying awake for
        runner = (build_runner(home, fakes.FakeAgents(), fakes.FakeSandboxes()) if fake
                  else real_runner(home, host.notify))
        port = runner.settings.dashboard_port
        try:
            runner.recover(crashed)  # before the dashboard, which takes decisions
            dashboard.serve(home, port, runner.running, runner.decide, runner.pause, runner.approvals,
                            runner.approve)
            log.info("started%s; dashboard at %s", ", with fake agents and sandboxes" if fake else "",
                     dashboard.url(port))
            threading.Thread(target=watch, args=(runner,), daemon=True).start()
            if not fake:
                threading.Thread(target=keep_awake, args=(runner,), daemon=True).start()
            while os.getppid() == supervisor:
                try:
                    busy = runner.start_next()
                except Exception as error:  # a broken queue or registry must not end the orchestrator
                    log.exception("could not take work")
                    runner.alerts.stuck("work", f"it can't take work: {error}")
                    busy = False
                if not busy:
                    time.sleep(1)
            log.warning("the process supervising this one has gone: stopping")
        except host.Stop:
            pass
        runner.shut_down()
        log.info("stopped")


def status(home):
    pid = host.running_pid(home)
    print(f"running (pid {pid}); dashboard: {dashboard.url(settings.load(home).dashboard_port)}" if pid
          else "not running")
    if not pid and host.gave_up(home):
        print(f"  {host.gave_up(home)}")
    if jobs.paused(home):
        print("new queue lines are paused; resume them on the dashboard")
    limited = limits.Limits(home, settings.load(home))
    waiting, warned = limited.waiting(), limited.warning()
    if waiting:
        print(f"waiting until {limits.clock(waiting[1])}: {waiting[0]}")
    elif warned:
        print(f"no new jobs until {limits.clock(warned)}: a usage limit is near")
    found = jobs.JobStore(home).all()
    for job in found:
        print(f"  {job['id']}  {job['stage']}" + (f"  ({job['note']})" if job["note"] else ""))
    for line, _, why in source.QueueSource(home).pending(jobs.unfinished(found), tracks.states(found)):
        if why:
            print(f"  not started: {line}  ({why})")
    for project, base in jobs.red_bases(home).items():
        print(f"  red base: {project}  ({', '.join(base['checks'])})")
    approved = approvals.Approvals(home)
    for project in approved.projects():
        lapsed = approved.lapsed(project)
        if lapsed:
            print(f"  needs your approval on the dashboard: {project}  ({dashboard.LAPSED[lapsed]})")
    for project, template in templates.states(home).items():
        if template.get("status") == "failed":
            print(f"  held: {project}  ({template.get('note')}; log: {home / 'templates' / f'{project}.log'})")


def main(argv):
    parser = argparse.ArgumentParser(prog="orchestrator")
    parser.add_argument("command", choices=("start", "stop", "status", "run", "work", "build", "init"))
    parser.add_argument("project", nargs="?", help="for `init` and `build`: the project")
    parser.add_argument("path", nargs="?", type=Path, help="for `init`: the project's repository")
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1],
                        help="the factory folder (default: the one holding this program)")
    parser.add_argument("--fake", action="store_true",
                        help="use fake agents and sandboxes; they commit made-up files to factory/ branches")
    args = parser.parse_args(argv)
    home = args.home.resolve()
    if (args.command in ("build", "init")) != bool(args.project) or args.path and args.command != "init":
        parser.error("`build` and `init` take a project, only `init` a path, and other commands neither")
    try:
        if args.command == "build":
            return build(home, args.project)
        if args.command == "init":
            return init(home, args.project, args.path)
        if args.command == "work":  # what `run` starts, and starts again after a crash
            serve(home, args.fake)
        elif args.command in ("start", "run"):
            why = None if args.fake else refusal(home, sbx.Sbx())
            if why:
                print(why)
                return 1
            port = settings.load(home).dashboard_port  # fail here, where the engineer can see it
            options = ["--fake"] if args.fake else []
            if args.command == "run":
                return host.supervise(home, host.command_line(home, "work", options),
                                      None if args.fake else host.notify)
            elif not host.running_pid(home) and not dashboard.port_is_free(port):
                print(f"Port {port} is in use. Stop what is using it, or set dashboard_port in config.json.")
                return 1
            else:
                pid = host.start(home, options)
                print(f"started (pid {pid}); dashboard: {dashboard.url(port)}")
        elif args.command == "stop":
            print("stopped" if host.stop(home) else "not running")
        else:
            status(home)
    except (settings.SettingsError, host.HostError) as error:
        print(error)
        return 1
    return 0
