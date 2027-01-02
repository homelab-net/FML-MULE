#!/bin/sh
# Install or update an FTX 2027 experimental node with one command.
#
# Usage, on a fresh Raspberry Pi OS (trixie) or Debian 13 node with internet:
#   curl -fsSL https://raw.githubusercontent.com/homelab-net/FML-MULE/ftx-2027-iec/os/ftx-2027-iec/bootstrap.sh | sudo sh
#
# What it does: installs git and Python if they are missing, clones this repository's FTX
# branch into /opt/fml-ftx/src (or brings an existing copy up to date with
# git pull), runs install.sh, and reboots. A new node comes up in setup mode,
# where everything else is done on the setup page. Running the same line on a
# node that is already set up updates its software and keeps its settings.
#
# Settings, for the laboratory and for forks; none is needed in the field:
#   FML_FTX_REPO=URL       repository to clone (default: the public repository)
#   FML_FTX_BRANCH=NAME    branch (default: ftx-2027-iec)
#   FML_FTX_SRC=DIR        where the copy lives (default: /opt/fml-ftx/src)
#   FML_FTX_LAB=1          pass --lab to install.sh and do not reboot
#
# EXPERIMENTAL TRACK, docs/experiments/ftx-2027-iec/ (backlog B-23).

set -eu

REPO_URL=${FML_FTX_REPO:-https://github.com/homelab-net/FML-MULE.git}
BRANCH=${FML_FTX_BRANCH:-ftx-2027-iec}
SRC=${FML_FTX_SRC:-/opt/fml-ftx/src}
LAB=${FML_FTX_LAB:-0}
CONF=/etc/fml-ftx

say() { printf '\n== bootstrap: %s ==\n' "$*"; }
die() {
  printf 'bootstrap.sh: %s\n' "$*" >&2
  exit 1
}

[ "$(id -u)" -eq 0 ] || die "run as root: curl ... | sudo sh"

# Debian updates itself just after its first start, and apt stops at once while it does
# (BB-196). apt-get(8) can wait for dpkg's lock, but "update" does not wait for its own.
apt_update() {
  tries=0
  until said=$(LC_ALL=C apt-get update -q 2>&1); do
    printf '%s' "$said" | grep -q "Could not get lock" || break
    [ "$tries" -lt 60 ] || break
    [ "$tries" -gt 0 ] || echo "Debian is updating itself. Waiting for it, up to 10 minutes."
    tries=$((tries + 1))
    sleep "${APT_WAIT:-10}"
  done
  printf '%s\n' "$said"
  ! printf '%s' "$said" | grep -q "^E: "
}

# git to fetch the software; Python and its YAML reader because install.sh
# writes the setup-mode files before it installs anything else. A minimal
# Ubuntu image has neither (laboratory run, 2026-12-14).
if ! command -v git >/dev/null 2>&1 || ! python3 -c 'import yaml' 2>/dev/null; then
  say "installing git and Python"
  apt_update
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 install -y -q git ca-certificates \
    python3 python3-yaml
fi

if [ -d "$SRC/.git" ]; then
  say "updating $SRC"
  # --ff-only: a copy someone changed by hand stops here instead of being
  # merged or overwritten.
  git -C "$SRC" pull --ff-only origin "$BRANCH" ||
    die "could not update $SRC with git pull; see the message above"
else
  say "downloading the node software"
  install -d -m 0755 "$(dirname "$SRC")"
  git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$SRC"
fi

# A node set up on the setup page is updated with its own settings; any other
# node (new, or still in setup mode) gets the same standard install.
if [ -f "$CONF/deployment.yml" ] && [ ! -e "$CONF/setup-mode" ]; then
  say "updating this node, keeping its settings"
  set -- --deployment "$CONF/deployment.yml" --node "$CONF/node.yml"
else
  say "standard install: setup mode"
  set -- --standard
fi
[ "$LAB" = 1 ] && set -- "$@" --lab

bash "$SRC/os/ftx-2027-iec/install.sh" "$@"

if [ "$LAB" = 1 ]; then
  say "done (laboratory: no reboot)"
  exit 0
fi
say "done; rebooting in 10 seconds"
sleep 10
systemctl reboot
