"""Calling agents: what each role returns, and the check that it did.

An agent caller has `run(role, sandbox, inputs) -> dict`. RealAgents runs `claude -p` in the sandbox;
fakes.FakeAgents stands in for it in tests.
"""
import json
import logging
import re
from pathlib import Path

import sandboxes
import sbx

log = logging.getLogger("orchestrator")

PROMPTS = Path(__file__).resolve().parents[2] / ".claude" / "agents"
SCREENSHOT_SCRIPT = Path(__file__).parent / "screenshot.py"
# The other credential's variable is unset, so that a second saved secret is never used instead.
CREDENTIALS = {"subscription": "CLAUDE_CODE_OAUTH_TOKEN", "api_key": "ANTHROPIC_API_KEY"}

REVIEWERS = ("security", "ux", "ui", "code")
LARGEST_RESULT = 200_000  # characters of one step's report, as JSON

_text = {"type": "string"}
_list = {"type": "array", "items": _text}


def _object(**properties):
    return {"type": "object", "properties": properties, "required": list(properties)}


_finding = _object(severity={"enum": ["blocking", "note"]}, location=_text, problem=_text, fix=_text)
_review = _object(verdict={"enum": ["PASS", "CHANGES"]}, findings={"type": "array", "items": _finding},
                  verified=_list)

SCHEMAS = {
    "spec-writer": _object(report=_text),
    # not_this_change: in a CI fix, why the failure is not the change's doing; else empty
    "builder": _object(report=_text, not_this_change=_text),
    **{f"reviewer-{kind}": _review for kind in REVIEWERS},
    "approver": _object(decision={"enum": ["APPROVE", "ESCALATE"]}, why=_list, for_human=_text,
                        commit_message=_text),
}


class AgentError(RuntimeError):
    pass


def _fits(value, schema):
    if "enum" in schema:
        return value in schema["enum"]
    kind = schema["type"]
    if kind == "string":
        return isinstance(value, str)
    if kind == "array":
        return isinstance(value, list) and all(_fits(each, schema["items"]) for each in value)
    return isinstance(value, dict) and all(
        name in value and _fits(value[name], schema["properties"][name]) for name in schema["required"])


def call(agents, role, sandbox, inputs):
    """Run one agent and return its structured result, or raise AgentError."""
    result = agents.run(role, sandbox, inputs)
    if not _fits(result, SCHEMAS[role]):
        raise AgentError(f"{role} returned no usable result")
    if len(json.dumps(result, ensure_ascii=False)) > LARGEST_RESULT:
        raise AgentError(f"{role}'s report is too long")
    return result


def agent_definition(role):
    """The factory's agent file as the --agents JSON. Passed inline, so a project's agent can't replace it."""
    _, head, body = (PROMPTS / f"{role}.md").read_text(encoding="utf-8").split("---\n", 2)
    fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
    tools = [tool.strip() for tool in fields["tools"].split(",")]
    # StructuredOutput returns the result; a tool list without it gets none.
    definition = {"description": fields["description"], "prompt": body, "model": fields["model"],
                  "tools": [*tools, "StructuredOutput"]}
    return {role: definition}, tools, fields["model"]


def prompt_for(role, job):
    folder = f"{sandboxes.SCRATCH}/{role}"
    said = (f"Job {job['id']}, project {job['project']}, round {job['round']}. Your input folder is {folder}. "
            f"The project is the current directory, based on commit {job['base_commit']}.")
    if role == "builder":
        said += f" Screenshots go in {sandboxes.SCREENSHOTS}; take them with {folder}/screenshot.py."
    return said


class RealAgents:
    def __init__(self, home, settings):
        self.home, self.settings = home, settings

    def run(self, role, sandbox, inputs):
        job = inputs["job"]
        minutes = self.settings.builder_minutes if role == "builder" else self.settings.step_minutes
        while True:
            interruptions = sandbox.interruptions
            try:
                return self._run(role, sandbox, job, minutes * 60)
            except sbx.SbxTimeout:
                sandbox.interrupt()
                raise AgentError(f"{role} took more than {minutes} minutes")
            except sbx.SbxTooMuch:
                sandbox.interrupt()  # the agent is still writing
                raise AgentError(f"{role} wrote too much output")
            except (sbx.SbxError, AgentError):
                if sandbox.interruptions == interruptions:
                    raise
                log.info("%s: run again, as another step's time limit stopped the sandbox", role)

    def _inputs(self, role, job):
        """What the step is given: the project's facts, and what earlier steps wrote."""
        folder = self.home / "jobs" / job["id"]
        files = {"job.json": json.dumps(job, indent=2).encode(),
                 "project.md": (self.home / "projects" / f"{job['project']}.md").read_bytes(),
                 "policy.md": (self.home / "policy.md").read_bytes()}
        for path in sorted(folder.rglob("*")):
            name = path.relative_to(folder).as_posix()
            if not path.is_file() or name in ("job.json", "change.patch", "halt") or name.startswith("logs/") \
                    or name.endswith(".tmp"):
                continue
            # a reviewer does not see what the others say in the same round
            if role.startswith("reviewer-") and name.startswith(f"round-{job['round']}/"):
                continue
            files[name] = path.read_bytes()
        return files

    def _run(self, role, sandbox, job, seconds):
        folder = f"{sandboxes.SCRATCH}/{role}"
        files = self._inputs(role, job)
        if role == "builder":
            files["screenshot.py"] = SCREENSHOT_SCRIPT.read_bytes()
            sandbox.put(sandboxes.SCREENSHOTS, {name.removeprefix("screenshots/"): data
                                                for name, data in files.items() if name.startswith("screenshots/")})
        sandbox.put(folder, files)
        definition, tools, model = agent_definition(role)
        # Popped, so that a run after a failed one starts a fresh session.
        session = sandbox.sessions.pop(role, None)
        command = ["claude", "-p", prompt_for(role, job), "--agents", json.dumps(definition), "--agent", role,
                   "--tools", ",".join(tools), "--model", model, "--strict-mcp-config",
                   "--permission-mode", "bypassPermissions", "--output-format", "stream-json", "--verbose",
                   "--json-schema", json.dumps(SCHEMAS[role])]
        if session:
            command += ["--resume", session]
        if self.settings.credential == "api_key":
            command += ["--max-budget-usd", str(self.settings.run_usd_limit)]
        unused = [name for kind, name in CREDENTIALS.items() if kind != self.settings.credential]
        command = ["sh", "-c", 'exec "$@" < /dev/null', "sh", "env", *(x for n in unused for x in ("-u", n)),
                   *command]
        try:
            output = sandbox.read(*command, workdir=sandbox.path, env=sandbox.declaration.env, timeout=seconds)
        except (sbx.SbxTimeout, sbx.SbxTooMuch):
            raise
        except sbx.SbxError as error:
            output = getattr(error, "output", b"")
            self._keep(job, role, output)
            reason = _result(output).get("result")
            raise AgentError(f"{role}: {reason}" if reason else str(error))
        self._keep(job, role, output)
        result = _result(output)
        structured = result.get("structured_output")
        # `subtype` alone is not enough: it can say success on an error.
        if result.get("is_error") is not False or structured is None:
            raise AgentError(f"{role} returned no usable result: {str(result.get('result', 'no result'))[:300]}")
        if role == "builder" and result.get("session_id"):
            sandbox.sessions[role] = result["session_id"]
        return structured

    def _keep(self, job, role, output):
        """The run's whole stream, for the engineer to read when something went wrong."""
        logs = self.home / "jobs" / job["id"] / "logs"
        logs.mkdir(exist_ok=True)
        number = sum(1 for path in logs.iterdir() if re.fullmatch(rf"{role}-\d+\.jsonl", path.name)) + 1
        (logs / f"{role}-{number}.jsonl").write_bytes(output[-10_000_000:])


def _result(output):
    """The last result event of a stream-json run, or {}."""
    for line in reversed(output.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return event
    return {}
