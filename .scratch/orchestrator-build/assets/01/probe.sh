#!/bin/bash
# Runs inside the sandbox. usage: probe.sh <clone>
cd "$1"
mkdir -p ~/.claude/agents && cp /tmp/agents/*.md ~/.claude/agents/
claude --version
S='{"type":"object","properties":{"first_sentence":{"type":"string"}},"required":["first_sentence"]}'
P='Do not use any tool except to return your result. Quote, word for word, the first sentence of the role instructions you were given.'
call() { echo "=== $1"; shift; claude -p "$P" "$@" --strict-mcp-config --permission-mode bypassPermissions --output-format stream-json --verbose --json-schema "$S" < /dev/null > /tmp/o.jsonl 2>/tmp/o.err; echo "exit $?"; head -c 600 /tmp/o.err
python3 - <<'PY'
import json
for l in open('/tmp/o.jsonl'):
    e=json.loads(l)
    if e.get('subtype')=='init': print('init model',e.get('model'),'tools',e.get('tools'),'mcp',e.get('mcp_servers'))
    if e.get('type')=='rate_limit_event': print('rate',json.dumps(e.get('rate_limit_info')))
    if e.get('type')=='result':
        print('is_error',e.get('is_error'),e.get('subtype'),'structured',e.get('structured_output'),'cost',e.get('total_cost_usd'),'session',e.get('session_id'))
        open('/tmp/sid','w').write(e.get('session_id',''))
PY
}
call "user-level agent" --agent reviewer-security
call "resume with --agent" --resume "$(cat /tmp/sid)" --agent reviewer-security
call "resume without --agent" --resume "$(cat /tmp/sid)"
mkdir -p .claude/agents
printf -- '---\nname: reviewer-security\ndescription: x\n---\nI am the PROJECT copy of this agent.\n' > .claude/agents/reviewer-security.md
call "project has same-named agent" --agent reviewer-security
J=$(python3 - <<'PY'
import json
t=open('/tmp/agents/reviewer-security.md').read().split('---\n',2)
print(json.dumps({"reviewer-security":{"description":"factory","prompt":t[2],"tools":["Read","Grep","Glob","Bash","Write"],"model":"sonnet"}}))
PY
)
call "--agents JSON against project copy" --agents "$J" --agent reviewer-security
call "--setting-sources user against project copy" --setting-sources user --agent reviewer-security
rm -rf .claude
call "agent that does not exist" --agent no-such-agent
