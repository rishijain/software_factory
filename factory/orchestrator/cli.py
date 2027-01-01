"""The commands, and putting the parts together."""
import argparse
import logging
import time
from functools import partial
from pathlib import Path

import dashboard
import fakes
import host
import jobs
import publishing
import settings
import source

log = logging.getLogger("orchestrator")


def build_runner(home, agents, sandboxes):
    return jobs.Runner(home, settings.load(home), source.QueueSource(home), agents, sandboxes,
                       publishing.LocalPublisher(home))


def serve(home):
    """The background process: run jobs until told to stop."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    with host.running(home):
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


def main(argv):
    parser = argparse.ArgumentParser(prog="orchestrator")
    parser.add_argument("command", choices=("start", "stop", "status", "run"))
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1],
                        help="the factory folder (default: the one holding this program)")
    parser.add_argument("--fake", action="store_true",
                        help="use fake agents and sandboxes; they commit made-up files to factory/ branches")
    args = parser.parse_args(argv)
    home = args.home.resolve()
    try:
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
