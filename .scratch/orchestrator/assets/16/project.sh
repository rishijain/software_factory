#!/bin/bash
# invoicemanagement setup commands. Run as root in the template build sandbox,
# with only Gemfile, Gemfile.lock and .ruby-version in /tmp/setup.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq --no-install-recommends imagemagick libvips-tools libheif1 libheif-plugin-libde265
cd /tmp/setup
ruby-build "$(sed 's/^ruby-//' .ruby-version)" /usr/local
bundle install --jobs 8
# Let the sandbox user add gems during a job.
chown -R agent:agent /usr/local/lib/ruby /usr/local/bin
cd / && rm -rf /tmp/setup /tmp/project.sh /tmp/ruby-build.* && apt-get clean
