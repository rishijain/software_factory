#!/bin/bash
# Runs inside the sandbox: four reviewers at once on one staged diff, sampling memory.
# usage: review.sh <clone>   (needs /tmp/agents/*.md, /tmp/agents_json.py, /tmp/policy.md)
cd "$1"
git reset -q --soft HEAD~2; git diff --cached --stat | tail -1
F=/home/agent/factory; J=$F/jobs/001-review-page
mkdir -p $F/projects $J/round-1 $J/screenshots /tmp/out
cp /tmp/policy.md $F/policy.md
cat > $F/projects/invoicemanagement.md <<P
# invoicemanagement
Rails app (Ruby, Postgres, importmap). Tests: \`CI=true RAILS_ENV=test bin/rails db:test:prepare test\`;
system tests: \`CI=true RAILS_ENV=test bin/rails test test/system\`. Lint: \`bin/rubocop\`.
Security scanner: \`bin/brakeman --no-pager\`. Screenshots are in the job's screenshots folder.
P
printf '{"id":"001-review-page","project":"invoicemanagement","worktree":"%s","feature":"Bulk upload with a review page, and no debit type field"}\n' "$1" > $J/job.json
printf '# Bulk upload and review page\n\n## Goal\nUpload several invoices, then review each before saving. Saved invoices are always debit.\n\n## Acceptance criteria\n- [ ] AC1: several files can be uploaded at once\n- [ ] AC2: each is shown on a review page before saving\n- [ ] AC3: a reviewed invoice is saved as debit\n\n## UI surface\ninvoices new, review, index, show\n' > $J/spec.md
printf '## Round 1\n### Changes\nSee the staged diff.\n' > $J/build.md
sudo pg_ctlcluster 18 main start
(CI=true RAILS_ENV=test bin/rails db:test:prepare >/tmp/out/prepare.log 2>&1)
# One screenshot for the UI and UX reviewers.
(RAILS_ENV=test timeout 60 bin/rails server -p 3111 >/tmp/out/server.log 2>&1 & echo $! >/tmp/out/server.pid)
for i in $(seq 30); do curl -s -o /dev/null localhost:3111 && break; sleep 1; done
timeout 40 chromium --headless --no-sandbox --disable-gpu --window-size=1200,900 --screenshot=$J/screenshots/invoices.png http://localhost:3111/invoices/new >/dev/null 2>&1
kill "$(cat /tmp/out/server.pid)" 2>/dev/null; sleep 2; ls -l $J/screenshots

AJ=$(python3 /tmp/agents_json.py /tmp/agents/reviewer-*.md)
SCHEMA='{"type":"object","properties":{"verdict":{"enum":["PASS","CHANGES"]},"findings":{"type":"array","items":{"type":"object","properties":{"severity":{"enum":["blocking","note"]},"location":{"type":"string"},"problem":{"type":"string"},"fix":{"type":"string"}},"required":["severity","location","problem","fix"]}},"verified":{"type":"array","items":{"type":"string"}}},"required":["verdict","findings","verified"]}'
used() { awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{print int((t-a)/1024)}' /proc/meminfo; }
free -m; echo "idle_used_MB $(used)"
(while :; do echo "$(date +%s) $(used)"; sleep 1; done) >/tmp/out/mem.log & SAMPLER=$!
start=$(date +%s); pids=()
for k in security ux ui code; do
  extra=""; [ $k = code ] && extra=" Run the whole test suite and the system tests, not only targeted ones, and rubocop on the whole project."
  ( claude -p "Job 001-review-page, project invoicemanagement, round 1. The factory folder is $F (read 'factory/...' paths there). The worktree is $1. Return your review as the structured result instead of writing a file.$extra" \
      --agents "$AJ" --agent reviewer-$k --tools Read,Grep,Glob,Bash,Write --add-dir $F \
      --strict-mcp-config --permission-mode bypassPermissions --output-format stream-json --verbose --json-schema "$SCHEMA" \
      < /dev/null > /tmp/out/$k.jsonl 2>/tmp/out/$k.err; echo "$k exit $? after $(($(date +%s)-start))s" ) & pids+=($!)
done
wait "${pids[@]}"; kill $SAMPLER
echo "wall $(($(date +%s)-start))s"
echo "peak_used_MB $(sort -k2 -n /tmp/out/mem.log | tail -1 | cut -d' ' -f2)"
free -m
echo "oom_lines $(sudo dmesg | grep -ciE 'out of memory|oom-kill')"
python3 - <<'PY'
import json
for k in ['security','ux','ui','code']:
    cmds=[]
    for l in open(f'/tmp/out/{k}.jsonl'):
        e=json.loads(l)
        if e.get('type')=='assistant':
            cmds+=[c['input'].get('command') for c in e['message']['content'] if c.get('type')=='tool_use' and c['name']=='Bash']
        if e.get('type')=='rate_limit_event': rate=e['rate_limit_info']
        if e.get('type')=='result':
            s=e.get('structured_output') or {}
            print(k,'is_error',e['is_error'],'verdict',s.get('verdict'),'findings',len(s.get('findings',[])),'turns',e['num_turns'],'cost',round(e['total_cost_usd'],3),'denials',len(e.get('permission_denials',[])))
            for v in s.get('verified',[]): print('    ',v[:220])
    for c in cmds:
        if c and any(w in c for w in ('test','rubocop','brakeman')): print('   $',c[:200])
    print('    five_hour',rate.get('unifiedWindows'))
PY
