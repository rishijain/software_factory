"""Everything that depends on the Mac: running in the background, being restarted after a crash, noticing
sleep, keeping awake and showing notifications."""
import contextlib
import fcntl
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


CRASHES, CRASH_SECONDS = 3, 600  # this many crashes in this long, and it stays off
SLEPT_SECONDS = 30  # less than this between the two clocks is not taken for sleep
STOP_SECONDS = 120  # how long `stop` waits: half-finished work is saved out of sandboxes first

log = logging.getLogger("orchestrator")


class HostError(RuntimeError):
    pass


class Stop(BaseException):
    """`stop` was asked for. Not an Exception, so that no step's error handling swallows it."""


def _lock_file(home):
    return home / "orchestrator.lock"


def log_file(home):
    return home / "orchestrator.log"


def _gave_up_file(home):
    return home / "gave-up"


def _crash_file(home):
    return home / "last-crash"


def _unclean_file(home):
    return home / "unclean"


def gave_up(home):
    """Why it was not restarted after crashing, or None."""
    try:
        return _gave_up_file(home).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None


def clocks():
    """For `slept_since`. The monotonic clock stands still while the Mac sleeps; the wall clock does not."""
    return time.time(), time.monotonic()


def slept_since(before):
    wall, awake = (now - then for now, then in zip(clocks(), before))
    return wall - awake > SLEPT_SECONDS


# The words are arguments to the script, never part of it: they may come from agents.
_NOTIFY = ("osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
           "-e", "end run", "--")


def _spawn(command):
    """Start one of the Mac's tools and leave it to itself. None if it can't be run."""
    try:
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except OSError as error:
        log.warning("can't run %s: %s", command[0], error)
        return None


def notify(title, message):
    """Show a Mac notification, without waiting for it."""
    _spawn([*_NOTIFY, title, message])


class KeepAwake:
    """While on, a plugged-in Mac does not sleep. On battery it sleeps as usual."""

    def __init__(self):
        self._holder = None

    def set(self, on):
        if on and (self._holder is None or self._holder.poll() is not None):
            # -s holds only on mains power; -w lets go if this process ends without doing so itself.
            self._holder = _spawn(["caffeinate", "-s", "-w", str(os.getpid())])
        elif not on and self._holder:
            self._holder.terminate()
            self._holder.wait()
            self._holder = None


@contextlib.contextmanager
def working(home):
    """For the worker's whole life. Yields whether the last one ended without being asked to: its interrupted
    steps then count against them. Turns SIGTERM into Stop, and writes down what a crash was."""
    unclean = _unclean_file(home)
    crashed = unclean.exists()

    def stop(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # don't interrupt the clean-up
        unclean.unlink(missing_ok=True)  # whatever is cut short from here on was asked for
        raise Stop

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    unclean.touch()
    try:
        yield crashed
    except Stop:
        pass
    except BaseException as error:
        _crash_file(home).write_text(f"{type(error).__name__}: {error}"[:500], encoding="utf-8")
        raise
    else:
        unclean.unlink(missing_ok=True)


def running_pid(home):
    """The orchestrator's pid, or None. It is running exactly while it holds the lock."""
    try:
        with open(_lock_file(home)) as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return int(lock.read() or 0) or None
    except FileNotFoundError:
        pass
    return None


@contextlib.contextmanager
def running(home):
    """Hold the lock for as long as the orchestrator runs. Yields the open lock file, for the worker to share."""
    with open(_lock_file(home), "a+") as lock:
        for attempt in range(20):  # `status` holds it for an instant
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if attempt == 19:
                    raise HostError("already running")
                time.sleep(0.05)
        lock.truncate(0)
        lock.write(str(os.getpid()))
        lock.flush()
        yield lock


def supervise(home, command, notify=None):
    """Run the worker, and run it again if it crashes: until it is told to stop, or has crashed too often.
    `notify(title, message)` is told if it gives up."""
    asked, child = False, None

    def stop(*_):
        nonlocal asked
        asked = True
        if child:
            child.terminate()

    with running(home) as lock:
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        _gave_up_file(home).unlink(missing_ok=True)
        crashes = []
        while not asked:
            _crash_file(home).unlink(missing_ok=True)
            # The worker holds the lock too, so that no second one starts while it outlives this process.
            child = subprocess.Popen(command, pass_fds=[lock.fileno()])
            if asked:  # asked to stop while it was being started
                child.terminate()
            code = child.wait()
            if asked or code == 0:
                break
            why = _why_crashed(home, code)
            crashes = [when for when in crashes if time.monotonic() - when < CRASH_SECONDS] + [time.monotonic()]
            if len(crashes) >= CRASHES:
                message = (f"it crashed {CRASHES} times in {CRASH_SECONDS // 60} minutes and stays off; "
                           f"last: {why}. See {log_file(home)}")
                _gave_up_file(home).write_text(message + "\n", encoding="utf-8")
                log.error("%s", message)
                if notify:
                    notify("Factory: stopped", message)
                return 1
            log.error("crashed (%s); starting again", why)
            time.sleep(1)
    return 0


def _why_crashed(home, code):
    try:
        return _crash_file(home).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return f"ended by {signal.Signals(-code).name}" if code < 0 else f"exit {code}"


def command_line(home, command, options):
    return [sys.executable, str(Path(__file__).parent), command, "--home", str(home), *options]


def start(home, options):
    """Start in the background and return the pid once it is up."""
    if running_pid(home):
        raise HostError(f"already running (pid {running_pid(home)})")
    with open(log_file(home), "a") as log:
        child = subprocess.Popen(
            command_line(home, "run", options),
            stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    for _ in range(100):
        if running_pid(home) == child.pid:
            return child.pid
        if child.poll() is not None:
            break
        time.sleep(0.1)
    raise HostError(f"did not start; see {log_file(home)}")


def stop(home):
    """True if it was running and has now ended."""
    pid = running_pid(home)
    if not pid:
        return False
    with contextlib.suppress(ProcessLookupError):  # a worker that outlived it is still letting go
        os.kill(pid, signal.SIGTERM)
    for _ in range(STOP_SECONDS * 10):
        if running_pid(home) != pid:
            return True
        time.sleep(0.1)
    raise HostError(f"pid {pid} did not stop within {STOP_SECONDS} seconds")
