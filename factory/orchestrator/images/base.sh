#!/bin/bash
# The shared base image. Run as root inside its build sandbox: no repo, no Claude calls.
# Changing this file rebuilds the base image and every project template.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
# 158 and later break Capybara 3.40's session reset ("* is not a valid URL").
CHROME_VERSION=157.0.8103.78
# The version the agent calls were checked on (ticket 01). Check them again before changing it.
CLAUDE_VERSION=2.1.306

rm -f /etc/apt/sources.list.d/docker.list /etc/apt/sources.list.d/github-cli.list
apt-get update -q
apt-get install -yq --no-install-recommends \
  build-essential pkg-config git curl unzip ca-certificates \
  libssl-dev libyaml-dev zlib1g-dev libffi-dev libgmp-dev libreadline-dev rustc \
  libpq-dev postgresql fonts-liberation fonts-noto-color-emoji

# Claude Code. Automatic updates are already off in the image this starts from.
su agent -c "/home/agent/.local/bin/claude install $CLAUDE_VERSION"
[ "$(su agent -c '/home/agent/.local/bin/claude --version' | cut -d' ' -f1)" = "$CLAUDE_VERSION" ]

# Ruby tooling; the Ruby version itself belongs to the project template.
git clone -q --depth 1 https://github.com/rbenv/ruby-build.git /tmp/ruby-build
PREFIX=/usr/local /tmp/ruby-build/install.sh
rm -rf /tmp/ruby-build

# Chrome for Testing and its matching driver.
for name in chrome chromedriver; do
  curl -fsS -o /tmp/$name.zip \
    https://storage.googleapis.com/chrome-for-testing-public/$CHROME_VERSION/linux-arm64/$name-linux-arm64.zip
  unzip -qo /tmp/$name.zip -d /opt && rm /tmp/$name.zip
done
sed 's/ *|.*//; s/ *(.*//; s/^libasound2$/libasound2t64/' /opt/chrome-linux-arm64/deb.deps |
  xargs apt-get install -yq --no-install-recommends
ln -sf /opt/chrome-linux-arm64/chrome /usr/local/bin/chrome
ln -sf /opt/chrome-linux-arm64/chrome /usr/local/bin/chromium
ln -sf /opt/chromedriver-linux-arm64/chromedriver /usr/local/bin/chromedriver

# selenium-webdriver ships no arm64 Linux selenium-manager; point it at ours.
install -m 755 /tmp/selenium-manager /usr/local/bin/selenium-manager
echo 'export SE_MANAGER_PATH=/usr/local/bin/selenium-manager' >> /etc/sandbox-persistent.sh

# bundler-audit's advisory list, so it runs without github.com. As fresh as the last build.
su agent -c 'git clone -q https://github.com/rubysec/ruby-advisory-db.git /home/agent/.local/share/ruby-advisory-db'

# Passwordless local Postgres for the sandbox user.
pg_ctlcluster 18 main start
su postgres -c 'createuser -s agent'
pg_ctlcluster 18 main stop
apt-get clean
rm -rf /tmp/base.sh /tmp/selenium-manager
