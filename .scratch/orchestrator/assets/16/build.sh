#!/bin/bash
# usage: build.sh <path to a clone of the project at its base branch>
# Builds factory-base:v1 and factory-invoicemanagement:v1 from nothing. Assumes `sbx policy init deny-all`.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$1

allow() { local s=$1; shift; for h in "$@"; do sbx policy allow network --sandbox "$s" "$h" >/dev/null; done; }
save() { sbx stop "$1" >/dev/null; sbx --no-input template save "$1" "$2"; sbx rm --force "$1" >/dev/null; }

SECONDS=0
sbx create --name build-base -t docker/sandbox-templates:claude-code shell >/dev/null
allow build-base ports.ubuntu.com:80 github.com:443 storage.googleapis.com:443
sbx cp "$here/base.sh" build-base:/tmp/base.sh
sbx cp "$here/selenium-manager" build-base:/tmp/selenium-manager
sbx exec -u root build-base bash /tmp/base.sh
save build-base factory-base:v1
echo "BASE_SECONDS=$SECONDS"

SECONDS=0
sbx create --name build-project -t factory-base:v1 --pull never shell >/dev/null
allow build-project ports.ubuntu.com:80 cache.ruby-lang.org:443 index.rubygems.org:443 rubygems.org:443
sbx exec build-project mkdir -p /tmp/setup
for f in Gemfile Gemfile.lock .ruby-version; do sbx cp "$repo/$f" build-project:/tmp/setup/$f; done
sbx cp "$here/project.sh" build-project:/tmp/project.sh
sbx exec -u root build-project bash /tmp/project.sh
save build-project factory-invoicemanagement:v1
echo "PROJECT_SECONDS=$SECONDS"
