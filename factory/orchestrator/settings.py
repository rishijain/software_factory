"""factory/config.json, with the spec's defaults."""
import dataclasses
import json


class SettingsError(ValueError):
    pass


@dataclasses.dataclass(frozen=True)
class Settings:
    jobs_at_once: int = 3
    credential: str = "subscription"
    daily_usd_limit: float | None = None
    run_usd_limit: float | None = None
    max_rounds: int = 2
    max_ci_fixes: int = 2
    builder_minutes: int = 60
    step_minutes: int = 20
    sandbox_memory: str = "6g"
    dashboard_port: int = 8765


def load(home):
    try:
        given = json.loads((home / "config.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        given = {}
    except ValueError as error:
        raise SettingsError(f"config.json is not valid JSON: {error}")
    if not isinstance(given, dict):
        raise SettingsError("config.json must be an object")
    for name, value in given.items():
        field = Settings.__dataclass_fields__.get(name)
        if not field:
            raise SettingsError(f"config.json: unknown setting {name!r}")
        if name == "credential":
            ok = value in ("subscription", "api_key")
        elif name == "sandbox_memory":
            ok = isinstance(value, str) and value != ""
        else:
            kinds = (int, float) if name.endswith("usd_limit") else int
            ok = (value is None and field.default is None) or (
                isinstance(value, kinds) and not isinstance(value, bool) and value > 0)
            ok = ok and not (name == "dashboard_port" and value > 65535)
        if not ok:
            raise SettingsError(f"config.json: bad value for {name}: {value!r}")
    return Settings(**given)
