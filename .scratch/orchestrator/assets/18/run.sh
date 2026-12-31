#!/bin/bash
# usage: run.sh <n> <clone>   One job: create, restrict, run Claude which runs the tests.
n=$1; repo=$2; name=t18-$n
start=$(date +%s)
sbx create --clone --name $name -t factory-invoicemanagement:v1 --pull never -m 6g --skills off shell "$repo" >create-$n.log 2>&1 || exit 1
sbx policy allow network --sandbox $name api.anthropic.com:443 >/dev/null
echo "created $(($(date +%s)-start))s"
sbx exec $name bash -c "cd '$repo' && sudo pg_ctlcluster 18 main start && claude -p 'Run these two commands from the current directory, one at a time: CI=true RAILS_ENV=test bin/rails db:test:prepare test ; then bin/rubocop. Report the numbers from their output. Do not change any file.' --model sonnet --tools Bash,Read --allowedTools Bash,Read --strict-mcp-config --output-format stream-json --verbose --json-schema '{\"type\":\"object\",\"properties\":{\"test_runs\":{\"type\":\"integer\"},\"failures\":{\"type\":\"integer\"},\"errors\":{\"type\":\"integer\"},\"rubocop_offenses\":{\"type\":\"integer\"}},\"required\":[\"test_runs\",\"failures\",\"errors\",\"rubocop_offenses\"]}' < /dev/null" >claude-$n.jsonl 2>claude-$n.err
echo "claude exit $? after $(($(date +%s)-start))s"
