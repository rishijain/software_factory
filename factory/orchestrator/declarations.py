"""factory/projects/<project>.toml: what a project needs and may reach. Enforced by code.

Jobs use the version the engineer approved (approvals.py), which is kept as text and parsed here.
"""
import dataclasses
import re
import tomllib

SERVICES = ("postgres",)
# A plain name and port: no wildcards, so that what is listed is all that is reachable.
HOST = re.compile(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]([a-z0-9-]*[a-z0-9])?:[0-9]{1,5}")
VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class DeclarationError(ValueError):
    pass


@dataclasses.dataclass(frozen=True)
class Declaration:
    setup: tuple = ()
    services: tuple = ()
    setup_hosts: tuple = ()
    job_hosts: tuple = ()
    env: dict = dataclasses.field(default_factory=dict)


def load(home, project):
    name = f"projects/{project}.toml"
    try:
        text = (home / name).read_bytes().decode()
    except FileNotFoundError:
        raise DeclarationError(f"no declaration: write factory/{name}")
    except ValueError as error:
        raise DeclarationError(f"{name} is not valid TOML: {error}")
    return parse(text, name)


def parse(text, name):
    try:
        given = tomllib.loads(text)
    except ValueError as error:
        raise DeclarationError(f"{name} is not valid TOML: {error}")

    def bad(why):
        raise DeclarationError(f"{name}: {why}")

    for key, value in given.items():
        if key not in Declaration.__dataclass_fields__:
            bad(f"unknown key {key!r}")
        if key == "env":
            if not (isinstance(value, dict) and all(
                    VARIABLE.fullmatch(k) and isinstance(v, str) for k, v in value.items())):
                bad("env must be a table of strings")
        elif not (isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)):
            bad(f"{key} must be a list of strings")
    for service in given.get("services", []):
        if service not in SERVICES:
            bad(f"unknown service {service!r}; only {', '.join(SERVICES)}")
    for host in [*given.get("setup_hosts", []), *given.get("job_hosts", [])]:
        if not HOST.fullmatch(host):
            bad(f"{host!r} is not a host and port, such as rubygems.org:443")
        # Claude is the one place the credential works. Job sandboxes get it from the orchestrator.
        domain = host.rsplit(":", 1)[0]
        if domain == "anthropic.com" or domain.endswith(".anthropic.com"):
            bad(f"{host} can't be listed: a template build must not reach Claude")
    return Declaration(**{key: value if key == "env" else tuple(value) for key, value in given.items()})
