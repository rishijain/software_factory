#!/bin/bash
cd "$1"
cp CLAUDE.md /tmp/claude.bak; printf '\nThe project codeword is PELICAN.\n' >> CLAUDE.md
mkdir -p .claude/agents
printf -- '---\nname: reviewer-security\ndescription: x\n---\nI am the PROJECT copy of this agent.\n' > .claude/agents/reviewer-security.md
J=$(python3 /tmp/agents_json.py /tmp/agents/reviewer-*.md)
S='{"type":"object","properties":{"first_sentence":{"type":"string"},"codeword":{"type":"string"}},"required":["first_sentence","codeword"]}'
P='Without using any tool but the one that returns your result: quote the first sentence of your role instructions, and give the project codeword from the project instructions, or "unknown".'
call() { echo "=== $1"; shift; claude -p "$P" "$@" --agent reviewer-security --strict-mcp-config --permission-mode bypassPermissions --output-format stream-json --verbose --json-schema "$S" < /dev/null > /tmp/o.jsonl 2>/tmp/o.err; echo "exit $?"
python3 - <<'PY'
import json
for l in open('/tmp/o.jsonl'):
    e=json.loads(l)
    if e.get('subtype')=='init': print('init',e.get('model'),e.get('tools') if len(e['tools'])<12 else '(all)')
    if e.get('type')=='result': print('is_error',e['is_error'],'structured',e.get('structured_output'))
PY
}
call "--agents" --agents "$J"
call "--agents + --tools" --agents "$J" --tools Read,Grep,Glob,Bash,Write
call "--setting-sources user" --setting-sources user
rm -rf .claude; cp /tmp/claude.bak CLAUDE.md
