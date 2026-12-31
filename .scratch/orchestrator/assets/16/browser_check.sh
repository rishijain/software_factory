#!/bin/bash
# Run inside a job sandbox: a throwaway system test, then a screenshot of the running app.
# Nothing is committed; the app has no system tests of its own.
sudo pg_ctlcluster 18 main start
mkdir -p test/system /tmp/shots
cat > test/application_system_test_case.rb <<'RUBY'
require "test_helper"

class ApplicationSystemTestCase < ActionDispatch::SystemTestCase
  driven_by :selenium, using: :headless_chrome, screen_size: [ 1280, 800 ]
end
RUBY
cat > test/system/probe_test.rb <<'RUBY'
require "application_system_test_case"

class ProbeTest < ApplicationSystemTestCase
  test "upload page runs JavaScript in Chrome" do
    visit root_path
    assert_selector "form"
    assert_equal 2, evaluate_script("1 + 1")
    save_screenshot "/tmp/shots/system.png"
  end
end
RUBY
export SE_CHROMEDRIVER=/usr/local/bin/chromedriver
RAILS_ENV=test bin/rails test test/system 2>&1 | grep -v pstore | tail -25

RAILS_ENV=development bin/rails db:prepare >/tmp/prepare.log 2>&1 || cat /tmp/prepare.log
RAILS_ENV=development bin/rails server -p 3000 >/tmp/server.log 2>&1 &
server=$!
for _ in $(seq 30); do curl -sf -o /dev/null localhost:3000/up && break; sleep 1; done
curl -s -o /dev/null -w "GET / -> %{http_code}\n" localhost:3000/
timeout 60 chromium --headless --disable-gpu --hide-scrollbars --user-data-dir=/tmp/profile \
  --window-size=1280,800 --virtual-time-budget=5000 --screenshot=/tmp/shots/app.png http://localhost:3000/ 2>&1 | tail -4
kill $server
ls -l /tmp/shots
