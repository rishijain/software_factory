#!/bin/bash
# Run inside a job sandbox after browser_check.sh. Everything here needs no network.
sudo pg_ctlcluster 18 main start 2>/dev/null
for c in "bin/rails db:test:prepare test" "bin/rails test test/system" "bin/rubocop" "bin/bundler-audit" "bin/importmap audit"; do
  CI=true RAILS_ENV=test $c >/tmp/c.log 2>&1; echo "$c -> exit $? $(grep -E 'runs,|offenses|aborted|No vulnerab|Vulnerabilities found' /tmp/c.log | tr '\n' ' ')"
done
