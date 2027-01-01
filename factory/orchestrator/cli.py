"""The commands, and putting the parts together."""
import argparse
import logging
import shlex
import time
from functools import partial
from pathlib import Path

import dashboard
import fakes
import host
import jobs
import publishing
import sbx
import settings
import source
import templates

log = logging.getLogger("orchestrator")


def build_runner(home, agents, sandboxes, templates=None):
    return jobs.Runner(home, settings.load(home), source.QueueSource(home), agents, sandboxes,
                       publishing.LocalPublisher(home), templates=templates)


def build_templates(home):
    return templates.Templates(home, publishing.LocalPublisher(home), sbx.Sbx(),
                               settings.load(home).sandbox_memory)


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


def serve(home):
    """The background process: run jobs until told to stop."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    with host.running(home):
        build_templates(home).forget_failures()  # a start is a chance to try failed builds again
        runner = build_runner(home, fakes.FakeAgents(), fakes.FakeSandboxes())
        port = runner.settings.dashboard_port
        dashboard.serve(home, port, partial(getattr, runner, "current"))
        log.info("started, with fake agents and sandboxes; dashboard at %s", dashboard.url(port))
        try:
            while True:
                try:
                    busy = runner.run_next()
                except Exception:  # a broken queue or registry must not end the orchestrator
                    log.exception("could not take work")
                    busy = False
                if not busy:
                    time.sleep(1)
        except host.Stop:
            log.info("stopped")


def status(home):
    pid = host.running_pid(home)
    print(f"running (pid {pid}); dashboard: {dashboard.url(settings.load(home).dashboard_port)}" if pid
          else "not running")
    for job in jobs.JobStore(home).all():
        print(f"  {job['id']}  {job['stage']}" + (f"  ({job['note']})" if job["note"] else ""))
    waiting = source.QueueSource(home)
    waiting.next_item()
    for line, why in waiting.skipped:
        print(f"  not started: {line}  ({why})")
    for project, template in templates.states(home).items():
        if template.get("status") == "failed":
            print(f"  held: {project}  ({template.get('note')}; log: {home / 'templates' / f'{project}.log'})")


def main(argv):
    parser = argparse.ArgumentParser(prog="orchestrator")
    parser.add_argument("command", choices=("start", "stop", "status", "run", "build"))
    parser.add_argument("project", nargs="?", help="for `build`: the project whose template to build")
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1],
                        help="the factory folder (default: the one holding this program)")
    parser.add_argument("--fake", action="store_true",
                        help="use fake agents and sandboxes; they commit made-up files to factory/ branches")
    args = parser.parse_args(argv)
    home = args.home.resolve()
    if (args.command == "build") != bool(args.project):
        parser.error("`build` takes a project, and only `build` does")
    try:
        if args.command == "build":
            return build(home, args.project)
        if args.command in ("start", "run"):
            if not args.fake:
                print("Real agents and sandboxes are not built yet (ticket 05). To try the job life with fakes, "
                      "which commits a made-up file to a factory/ branch, add --fake.")
                return 1
            port = settings.load(home).dashboard_port  # fail here, where the engineer can see it
            if args.command == "run":
                serve(home)
            elif not host.running_pid(home) and not dashboard.port_is_free(port):
                print(f"Port {port} is in use. Stop what is using it, or set dashboard_port in config.json.")
                return 1
            else:
                pid = host.start(home, ["--fake"])
                print(f"started (pid {pid}); dashboard: {dashboard.url(port)}")
        elif args.command == "stop":
            print("stopped" if host.stop(home) else "not running")
        else:
            status(home)
    except (settings.SettingsError, host.HostError) as error:
        print(error)
        return 1
    return 0
