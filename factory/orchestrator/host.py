"""Everything that depends on the Mac: running in the background. (Alerts and keep-awake come later.)"""
import contextlib
import fcntl
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


class HostError(RuntimeError):
    pass


class Stop(BaseException):
    """`stop` was asked for. Not an Exception, so that no step's error handling swallows it."""


def _lock_file(home):
    return home / "orchestrator.lock"


def log_file(home):
    return home / "orchestrator.log"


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
    """Hold the lock for as long as the orchestrator runs, and turn SIGTERM into Stop."""
    with open(_lock_file(home), "a+") as lock:
        for attempt in range(20):  # `status` holds it for an instant
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if attempt == 19:
                    raise HostError("already running")
                time.sleep(0.05)

        def stop(*_):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)  # don't interrupt the clean-up
            raise Stop

        signal.signal(signal.SIGTERM, stop)
        lock.truncate(0)
        lock.write(str(os.getpid()))
        lock.flush()
        yield


def start(home, options):
    """Start in the background and return the pid once it is up."""
    if running_pid(home):
        raise HostError(f"already running (pid {running_pid(home)})")
    with open(log_file(home), "a") as log:
        child = subprocess.Popen(
            [sys.executable, str(Path(__file__).parent), "run", "--home", str(home), *options],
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
    os.kill(pid, signal.SIGTERM)
    for _ in range(300):
        if running_pid(home) != pid:
            return True
        time.sleep(0.1)
    raise HostError(f"pid {pid} did not stop within 30 seconds")
