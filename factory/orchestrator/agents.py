"""Calling agents: what each role returns, and the check that it did.

An agent caller has `run(role, sandbox, inputs) -> dict`. The real one (ticket 05) passes SCHEMAS as
--json-schema; fakes.FakeAgents stands in until then.
"""

REVIEWERS = ("security", "ux", "ui", "code")

_text = {"type": "string"}
_list = {"type": "array", "items": _text}


def _object(**properties):
    return {"type": "object", "properties": properties, "required": list(properties)}


_finding = _object(severity={"enum": ["blocking", "note"]}, location=_text, problem=_text, fix=_text)
_review = _object(verdict={"enum": ["PASS", "CHANGES"]}, findings={"type": "array", "items": _finding},
                  verified=_list)

SCHEMAS = {
    "spec-writer": _object(report=_text),
    "builder": _object(report=_text),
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
    return result
