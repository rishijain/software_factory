#!/bin/bash
cd "$1"
rm -rf .claude
S='{"type":"object","properties":{"first_sentence":{"type":"string"}},"required":["first_sentence"]}'
P='Quote, word for word, the first sentence of the role instructions you were given.'
call() { echo "=== $1"; shift; claude -p "$P" "$@" --strict-mcp-config --permission-mode bypassPermissions --output-format stream-json --verbose --json-schema "$S" < /dev/null > /tmp/o.jsonl 2>/tmp/o.err; echo "exit $?"; head -c 300 /tmp/o.err
python3 - <<'PY'
import json
for l in open('/tmp/o.jsonl'):
    e=json.loads(l)
    if e.get('subtype')=='init': print('init tools',e.get('tools') if len(e.get('tools'))<12 else '(all %d)'%len(e['tools']))
    if e.get('type')=='result':
        print('is_error',e.get('is_error'),'structured',e.get('structured_output'),'| text:',str(e.get('result'))[:200])
        open('/tmp/sid','w').write(e.get('session_id',''))
PY
}
A=~/.claude/agents/reviewer-security.md
call "as is" --agent reviewer-security
call "as is + --tools" --agent reviewer-security --tools Read,Grep,Glob,Bash,Write
call "as is + --allowedTools StructuredOutput" --agent reviewer-security --allowedTools StructuredOutput
cp $A /tmp/orig.md
sed -i 's/^tools: .*/&, StructuredOutput/' $A; grep ^tools $A
call "StructuredOutput added to file tools" --agent reviewer-security
call "resume of that, with --agent" --resume "$(cat /tmp/sid)" --agent reviewer-security
sed -i '/^tools:/d' $A
call "no tools line in file, --tools on command line" --agent reviewer-security --tools Read,Grep,Glob,Bash,Write
cp /tmp/orig.md $A
sed -i 's/^tools: .*/&, StructuredOutput/' $A
mkdir -p .claude/agents
printf -- '---\nname: reviewer-security\ndescription: x\n---\nI am the PROJECT copy of this agent.\n' > .claude/agents/reviewer-security.md
call "project same-named agent, plain --agent" --agent reviewer-security
call "project same-named agent, --setting-sources user" --setting-sources user --agent reviewer-security
rm -rf .claude; cp /tmp/orig.md $A
