"""Usage limits and spending caps: what the whole factory waits for, and until when.

Claude's own warnings and limits come from the `rate_limit_event` lines of a run, and are kept in
factory/limits.json. With an API key, what the runs cost is kept in factory/spend.json. Both outlast a restart.

Everything read from a run comes from a sandbox, so it is not taken at its word.
"""
import contextlib
import datetime
import json
import logging
import math
import os
import re
import secrets
import threading
import time

import settings as configured

log = logging.getLogger("orchestrator")

UNKNOWN_RESET = 3600  # seconds to wait when a limit does not say when it resets
SHORTEST_WAIT = 60
LONGEST_WAIT = 8 * 24 * 3600  # a weekly limit, and a day to spare
SMALLEST_RUN = 0.01  # dollars: with less than this left, the day's limit is reached
LIMIT_TEXT = re.compile(r"hit your [\w -]{0,40}limit", re.I)  # "You've hit your weekly limit · resets ..."


class LimitReached(Exception):
    """A run could not go on. `until`: when Claude's limit resets; None for the daily spending limit."""

    def __init__(self, until=None):
        super().__init__("a limit is reached")
        self.until = until


def _events(output):
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _reset(info):
    """When to carry on after the limit this event is about."""
    now, given = time.time(), info.get("resetsAt")
    if not _number(given):
        return now + UNKNOWN_RESET
    return min(max(given, now + SHORTEST_WAIT), now + LONGEST_WAIT)


def signals(output):
    """What a run's output says about Claude's limits: {"rejected" | "warned" | "overage": when it resets}."""
    found, failed, texts = {}, True, []
    for event in _events(output):
        if event.get("type") == "result":
            failed = event.get("is_error") is not False
            texts.append(str(event.get("result", "")))
        info = event.get("rate_limit_info")
        if event.get("type") != "rate_limit_event" or not isinstance(info, dict):
            continue
        said = [name for name, applies in (("rejected", info.get("status") == "rejected"),
                                           ("warned", info.get("status") == "allowed_warning"),
                                           ("overage", info.get("isUsingOverage") is True)) if applies]
        for name in said:
            found[name] = max(found.get(name, 0), _reset(info))
    if not failed:
        found.pop("rejected", None)  # it got through all the same
    elif "rejected" not in found and any(LIMIT_TEXT.search(text) for text in texts):
        found["rejected"] = time.time() + UNKNOWN_RESET
    return found


def worth_recording(output):
    """The lines that show how a limit looked when it ended a run, or None if this run shows none."""
    lines = [event for event in _events(output) if event.get("type") in ("rate_limit_event", "result")]
    ended = any(event.get("type") == "result" and event.get("is_error") is not False
                and (event.get("api_error_status") == 429 or LIMIT_TEXT.search(str(event.get("result", ""))))
                for event in lines)
    return lines if ended or "rejected" in signals(output) else None


def cost(output):
    """What a run says it cost in dollars, or None if it did not say."""
    for event in reversed(list(_events(output))):
        if event.get("type") == "result":
            value = event.get("total_cost_usd")
            return value if _number(value) and value >= 0 else None
    return None


class Limits:
    def __init__(self, home, settings):
        self.home, self.settings = home, settings
        self._lock = threading.Condition()

    def _read(self, name):
        try:
            found = json.loads((self.home / name).read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return {}
        return found if isinstance(found, dict) else {}

    def _write(self, name, data):
        temporary = self.home / f"{name}.tmp"
        temporary.write_text(json.dumps(data), encoding="utf-8")
        os.replace(temporary, self.home / name)

    # ---- Claude's own limits ----
    def _until(self, key, until):
        with self._lock:
            found = self._read("limits.json")
            if until > found.get(key, 0):
                self._write("limits.json", {**found, key: until})
                return True
        return False

    def hit(self, until):
        """A usage limit is reached: everything that needs Claude waits."""
        if self._until("reached", until):
            log.warning("a usage limit is reached: waiting until %s", clock(until))

    def warn(self, until):
        """A usage limit is near: no new jobs."""
        if self._until("warned", until):
            log.warning("a usage limit is near: no new jobs until %s", clock(until))

    def warning(self):
        """Until when no new jobs start, or None."""
        until = self._read("limits.json").get("warned", 0)
        return until if until > time.time() else None

    def usage_reached(self):
        """Until when Claude's usage limit holds, or None."""
        until = self._read("limits.json").get("reached", 0)
        return until if until > time.time() else None

    def waiting(self):
        """(why, until when) nothing that needs Claude can run, or None."""
        until = self.usage_reached()
        if until:
            return "a usage limit is reached", until
        limit = self.daily_limit()
        if limit is not None and limit - self._spend()["spent"] < SMALLEST_RUN:
            midnight = datetime.datetime.combine(datetime.date.today() + datetime.timedelta(days=1), datetime.time())
            return f"the daily spending limit of ${limit:.2f} is reached", midnight.timestamp()
        return None

    # ---- an API key's spending ----
    def daily_limit(self):
        """Read again each time, so that the engineer can raise it while jobs wait."""
        if self.settings.credential != "api_key":
            return None
        with contextlib.suppress(configured.SettingsError, OSError):
            return configured.load(self.home).daily_usd_limit or self.settings.daily_usd_limit
        return self.settings.daily_usd_limit  # config.json is half edited

    def _spend(self):
        """{"day", "spent" today, "open": {run: the most it may still turn out to cost}}."""
        found, today = self._read("spend.json"), datetime.date.today().isoformat()
        return {"day": today, "spent": found.get("spent", 0) if found.get("day") == today else 0,
                "open": found.get("open", {})}

    def reserve(self, given_up):
        """Set money aside for one run: (its key, the most it may cost). Waits while other runs hold what is
        left. `given_up` says that the run is no longer wanted; then the answer is None."""
        with self._lock:
            while not given_up():
                spend, limit = self._spend(), self.daily_limit()
                left = limit - spend["spent"]
                if left < SMALLEST_RUN:
                    raise LimitReached()
                free = left - sum(spend["open"].values())
                if free >= SMALLEST_RUN:
                    key, amount = secrets.token_hex(8), min(self.settings.run_usd_limit, free)
                    spend["open"][key] = amount
                    self._write("spend.json", spend)
                    return key, amount
                self._lock.wait(1)
        return None

    def settle(self, key, spent=None):
        """A run has ended. One that did not say what it cost is taken to have cost all it was allowed."""
        with self._lock:
            spend = self._spend()
            allowed = spend["open"].pop(key, 0)
            spend["spent"] += allowed if spent is None else spent
            self._write("spend.json", spend)
            self._lock.notify_all()

    def settle_left_over(self):
        """At a start: runs that an earlier orchestrator did not see the end of."""
        for key in list(self._spend()["open"]):
            self.settle(key)


def clock(until):
    return f"{datetime.datetime.fromtimestamp(until):%H:%M on %d %b}"
