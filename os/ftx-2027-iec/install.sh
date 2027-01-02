#!/bin/bash
# Install one FTX 2027 experimental node on a standard Linux distribution.
#
# Usage:
#   sudo os/ftx-2027-iec/install.sh --standard [--lab]
#   sudo os/ftx-2027-iec/install.sh --configure [--lab]
#   sudo os/ftx-2027-iec/install.sh --deployment FILE --node FILE
#        [--secrets FILE] [--maps DIR] [--lab]
#   Optional prebuilt offline UI: --browser-ui ZIP --browser-ui-sha256 HASH
#
#   --standard    the same install on every node, with no file to write: all
#                 the software for either role, then setup mode, in which the
#                 node broadcasts an open setup Wi-Fi, named at the end; the setup
#                 wizard first sets its password, then picks TAK host or client (backlog B-16, in progress).
#   --configure   apply the files the setup wizard wrote in /etc/fml-ftx. Needs
#                 no internet: it downloads nothing, so --standard comes first.
#                 With --standard as well: back into setup mode with no
#                 internet, as ftx_teardown.py runs it after an exercise.
#
#   --deployment  the deployment file every node shares (examples/deployment.yml)
#   --node        this node's file (examples/nodes/mule-a.yml)
#   --secrets     private file for this node's role. Only the standby
#                 receives the replica token among access nodes.
#   --maps        a directory of <map-id>.mbtiles files to install
#   --lab         install and configure the services but leave the host's
#                 network alone: no bridge, no access point, no DHCP, nothing
#                 enabled at boot. For a cloud machine or a laptop test.
#
# EXPERIMENTAL TRACK, docs/experiments/ftx-2027-iec/. Run it from a checkout of
# this repository, with internet access, before the exercise: it downloads
# pinned packages. The node then runs with no internet at all.
#
# Supported: Debian 13 and Raspberry Pi OS (trixie) on arm64, Ubuntu 24.04 on
# x86_64 for laboratory use. Anything else is refused rather than guessed at.

set -eu

# --- pinned inputs -----------------------------------------------------------
# Every download is a fixed version, and every binary is checked against the
# SHA-256 recorded here on 2026-12-13 from the upstream release.
OTS_VERSION=1.8.4
# The TAK server's web pages, with this node's own maps in place of internet ones:
# OpenTAKServer-UI at FTX_UI_SOURCE, changed by patch-ots-map.mjs and built by
# tools/build-ftx-ui.sh. The published build is stock pages plus those changes.
FTX_UI=ftx-browser-map-3
FTX_UI_URL=https://github.com/homelab-net/FML-MULE/releases/download
FTX_UI_SHA256=5eec690ad7f9b8b60146cfde5537ce38977ecdf493e831bcc3412642aebcec4d
# SHA-256 of patch-ots-map.mjs, ftx-participant.css,
# ftx-map-tools.ts, then ftx-live-video.ts, as built.
# shellcheck disable=SC2034 # read by test_ftx_freeze.py
FTX_UI_INPUTS=eb54bfe25de955db90f8f179c089cbd836c4b3402232881ed29d8662fbd07ff3
FTX_UI_SOURCE=e2a9976b0494acadc777a2f94923c84348ff48a1
MARTIN_VERSION=2.1.0
MARTIN_SHA256_X86_64=180a590355aae41814fdac53e352a99127c5828fd6ca587089b9a3cfcf3e1744
MARTIN_SHA256_AARCH64=bdef9aeada6fe20965e3dc2007265e18bca81761c2147dc391c6fd46f7fd1007
PYTAK_VERSION=7.6.1
# The live video program (B-51, MIT licence), from the release's checksums.sha256.
MEDIAMTX_VERSION=1.23.0
MEDIAMTX_SHA256_X86_64=cd82c51ba450f2a495a54e3a2780c63cfe06fc2686ef453171b71759f1c30bbc
MEDIAMTX_SHA256_AARCH64=012019f4a4b63f3b6a0fded157ec849b0731e16a650e074ce0111f6769dbb8ef
# OpenTAKServer's marker pictures, which it would fetch itself at its first start
# and make the setup page wait for (BB-195). From its own installer's repository.
ICONS_COMMIT=60db00e1ac40d9ee0182a0c029ac329e9bb73921
ICONS_SHA256=7733ac2d1959d2ab68b1e23d5b886b2847a5551f121110be59e6ef9a0299ce3a
# An offline rebuild kit (ftx_freeze.py kit; Program Owner, 2026-12-18): when
# set, every download above comes from the kit instead of the internet, still
# checked against the same versions and hashes.
KIT=${FML_FTX_KIT:-}
# A folder of HaLow files for a Pi 4 with the HT-HC01P HAT (backlog B-13): the
# node then also gets the HaLow kernel. Its contents are described at --folder in
# halow-hat/install-on-pi.sh. Without it the stock kernel stays.
HALOW=${FML_FTX_HALOW:-}

PREFIX=/opt/fml-ftx
CONF=/etc/fml-ftx
STATE=/var/lib/fml-ftx
OTS_HOME=/var/lib/ots

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)

die() {
  printf 'install.sh: %s\n' "$*" >&2
  exit 1
}
say() { printf '\n== %s ==\n' "$*"; }

# OpenTAKServer's database role, its database and PostGIS, made once, with the
# role's password from the database URI in ENV_FILE (ots.env).
# The password goes to psql on standard input, from printf, a shell builtin, so
# it is on no command line: proc(5), /proc/[pid]/cmdline "holds the complete
# command line for the process", which any local user can read. psql(1):
# "ON_ERROR_STOP ... By default, command processing continues after an error";
# set, a refused statement still fails the install as -c did.
ots_database() {
  dbpass=$(sed -n 's|^SQLALCHEMY_DATABASE_URI=.*ots:\([^@]*\)@.*|\1|p' "$1")
  if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='ots'" | grep -q 1; then
    printf "CREATE ROLE ots LOGIN PASSWORD '%s';\n" "$dbpass" |
      runuser -u postgres -- psql -q -v ON_ERROR_STOP=1
  fi
  if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='ots'" | grep -q 1; then
    runuser -u postgres -- psql -q -c "CREATE DATABASE ots OWNER ots;"
  fi
  # OpenTAKServer hands PostgreSQL times in UTC for columns that hold no time
  # zone, and PostgreSQL turns them into its own (BB-106). Only while the database
  # has none of OpenTAKServer's tables: stored times would be read hours off. Not
  # tied to making it, or an install cut short there would never do this. ALTER
  # DATABASE: "Whenever a new session is subsequently started in that database,
  # the specified value becomes the session default value."
  if ! runuser -u postgres -- psql -d ots -tAc "SELECT 1 FROM pg_tables WHERE tablename='alembic_version'" | grep -q 1; then
    runuser -u postgres -- psql -q -c "ALTER DATABASE ots SET timezone TO 'UTC';"
  fi
  runuser -u postgres -- psql -q -d ots -c "CREATE EXTENSION IF NOT EXISTS postgis;"
}

# Whether the database already holds the newest version in $site's migrations.
# No for anything unclear, so the upgrade then runs and says what is wrong.
ots_schema_current() {
  newest=$(python3 "$HERE/ots_schema_head.py" "$site/migrations/versions") || return 1
  held=$(runuser -u postgres -- psql -tA -d ots -c 'SELECT version_num FROM alembic_version' 2>/dev/null) || return 1
  [ -n "$newest" ] && [ "$held" = "$newest" ]
}

# OpenTAKServer 1.8.4 makes no index on its message history but the row number,
# and reads all of it several times for each phone that connects. With 118,853
# messages on a Pi 4 held at 600 MHz by low voltage (2026-12-27), 10 phones waited
# over 15 s for most chat; with these, for none (BB-111). A replica carries them.
# The third holds only what ftx_presence.py's _missed_points looks for, 221 rows of
# the 118,853, and serves it only while the two say the same.
ots_indexes() {
  runuser -u postgres -- psql -q -v ON_ERROR_STOP=1 -d ots \
    -c "CREATE INDEX IF NOT EXISTS ftx_cot_uid ON cot (uid, id)" \
    -c "CREATE INDEX IF NOT EXISTS ftx_cot_type ON cot (type, id)" \
    -c "CREATE INDEX IF NOT EXISTS ftx_cot_point ON cot (uid, id)
      WHERE (type LIKE 'a-%' OR type LIKE 'b-m-p-%')
      AND NOT (type LIKE 'a-f-%' AND how LIKE 'm-%') AND xml NOT LIKE '%<takv %'"
}

# OpenTAKServer's own set-up steps. Each flask start costs 17.6 s on a Pi 4
# (2026-12-21), which people wait through on a takeover, so a step whose work
# is there already is not started. OpenTAKServer 1.8.4 does nothing in those
# cases: cli.py generate_config returns on "config.yml already exists", and
# certificate_authority.py create_ca does its work only "if not
# self.check_if_ca_exists()", which looks for ca.pem.
ots_steps() {
  [ -e "$OTS_HOME/config.yml" ] || ots_flask ots generate-config
  python3 "$HERE/ots_config.py" "$OTS_HOME/config.yml"
  ots_schema_current || ots_flask db upgrade
  # Without them the node is slow, not broken.
  ots_indexes || echo "warning: the message history has no index; phones connect slowly" >&2
  [ -e "$OTS_HOME/ca/ca.pem" ] || ots_flask ots create-ca
}

# systemctl enable takes about 3 s on a Pi 4, enabled or not (2026-12-21), so
# what is already as wanted is left alone.
ots_database_up() {
  if ! systemctl is-enabled -q postgresql || ! systemctl is-active -q postgresql; then
    systemctl enable --now postgresql
  fi
}

# Enable or disable units for the next start. systemctl(1), --no-reload: "When
# used with enable, disable, ... do not implicitly reload daemon configuration
# after executing the changes". Each reload took 2.5 to 4.4 s on a Pi 4, about
# fifteen times in one install, before a restart that reads every unit anyway
# (2026-12-21). A unit with an init script too goes through
# systemd-sysv-install, which reloads regardless: that one only when needed.
units_on() {
  todo=''
  for unit in "$@"; do
    [ -e "${SYSV:-/etc/init.d}/$unit" ] && systemctl is-enabled -q "$unit" && continue
    todo="$todo $unit"
  done
  # shellcheck disable=SC2086
  [ -z "$todo" ] || systemctl enable --no-reload $todo
}
units_off() {
  systemctl disable --no-reload "$@" 2>/dev/null || true
}

# A node that was the standby, was cleared and joined again as another node keeps
# the standby's units. Its copy of the host then failed every 30 s (BB-115).
drop_standby() { # rendered units, installed units
  [ "$ROLE" = authority ] || [ -e "$1/ftx-replica-pull.timer" ] && return 0
  units_off ftx-replica-pull.timer ftx-failover.timer
  rm -f "$2/ftx-replica-pull.timer" "$2/ftx-replica-pull.service"
}

# RabbitMQ and Erlang's port mapper, on loopback only.
# Debian starts the port mapper (4369) from epmd.socket, which does not read
# ERL_EPMD_ADDRESS. systemd.socket(5), ListenStream=: "If the empty string is
# assigned to any of these options, the list of addresses to listen on is
# reset".
# --configure ends by restarting the node, which applies this; stopping and
# starting the broker as well took 28 s of it (Pi 4, 2026-12-21). OpenTAKServer's
# own set-up steps do not need the broker (virtual node, 2026-12-21).
ots_bus() {
  dropin=${UNITS:-/etc/systemd/system}/epmd.socket.d/ftx-loopback.conf
  want='[Socket]
ListenStream=
ListenStream=127.0.0.1:4369'
  if [ "$(cat "$dropin" 2>/dev/null)" != "$want" ]; then
    install -d -m 0755 "$(dirname "$dropin")"
    printf '%s\n' "$want" >"$dropin"
    systemctl daemon-reload
  fi
  systemctl is-enabled -q rabbitmq-server || systemctl enable rabbitmq-server
  [ "$OFFLINE" -eq 0 ] || return 0
  systemctl stop rabbitmq-server epmd.service epmd.socket
  systemctl start epmd.socket rabbitmq-server
}

# The broker keeps this until a mission reset, which sets it again itself. A takeover
# (--configure) does not wait for it. Without it the node works, with longer queues.
ots_queue_limit() {
  [ "$OFFLINE" -eq 0 ] || return 0
  "$HERE/queue-limit.sh" >/dev/null ||
    echo "warning: no limit on the messages that wait for each phone" >&2
}

# keep_line FILE KEY [VALUE]: leave one KEY=VALUE line in FILE, at its end; without
# VALUE leave none. The password files are not made again from anything, and one that
# was written in place came back full of zeros after a power cut (2026-12-27).
keep_line() {
  (
    umask 077
    {
      sed "/^$2=/d" "$1"
      [ "$#" -lt 3 ] || printf '%s=%s\n' "$2" "$3"
    } >"$1.new"
  )
  swap_in "$1.new" "$1"
}

# swap_in NEW FILE: put NEW in FILE's place, whole and on the card, with FILE's owner
# and mode. The same content is not written again. sync(1): "If one or more files are
# specified, sync only them, or their containing file systems."
swap_in() {
  if cmp -s "$1" "$2"; then
    rm -f "$1"
    return 0
  fi
  chown --reference="$2" "$1"
  chmod --reference="$2" "$1"
  sync "$1"
  mv -f "$1" "$2"
  sync "$(dirname "$2")"
}

# publish_rendered FROM TO: move the rendered files into place, each one whole even if
# the power fails (ftx_durable.publish_tree). O-11 found it for networkd's files. In
# one process: one for each file took 1 s more on a Pi 4 (BB-94).
publish_rendered() {
  python3 - "$HERE" "$1" "$2" <<'PYEOF'
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from ftx_durable import publish_tree

SECRET = ("etc/hostapd/ftx.conf", "etc/fml-ftx/nodes.key")
publish_tree(
    Path(sys.argv[2]),
    Path(sys.argv[3]),
    lambda name: name in SECRET or name.startswith("etc/wpa_supplicant/"),
)
PYEOF
}

# A node that changes role ends by restarting, and stopping the broker is 8 s of
# that (BB-94). Nothing needs it by then, so it stops while the rest is written,
# and starts again with the node.
bus_down_early() {
  [ "$OFFLINE" -eq 1 ] && [ -f "$CONF/role.pending" ] || return 0
  systemctl stop --no-block rabbitmq-server || true
}

# Raspberry Pi OS runs cloud-init at every start, before the network: 4 s of a
# takeover (BB-94). Its work, the first start, is done once this runs. The file
# is the documented switch: cloud-init documentation, "Disable cloud-init".
no_cloud_init() {
  [ ! -d "${CLOUD:-/etc/cloud}" ] || touch "${CLOUD:-/etc/cloud}/cloud-init.disabled"
}

# Patching loads OpenTAKServer to check its database versions, 5 to 9 s of a
# takeover (BB-94). It is skipped only while the patchers and every file they were
# last run on are as they left them: any other version, or a changed file, runs it.
ots_patch() {
  sums=$PREFIX/ots-patched.sha256
  if [ -s "$sums" ] && sha256sum --check --status --strict "$sums" 2>/dev/null; then
    return 0
  fi
  rm -f "$sums"
  "$PREFIX/ots-venv/bin/python" "$HERE/patch-ots-position.py" "$site"
  "$PREFIX/ots-venv/bin/python" "$HERE/patch-ots-files.py" "$site"
  "$PREFIX/ots-venv/bin/python" "$HERE/patch-ots-video.py" "$site"
  find "$site" "$HERE/patch-ots-position.py" "$HERE/patch-ots-files.py" "$HERE/patch-ots-video.py" -type f -name '*.py' -exec sha256sum {} + >"$sums.new"
  mv "$sums.new" "$sums"
}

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

# download FILE ADDRESS [SECONDS]. On a weak internet link one connection can slow to
# almost nothing and stay there, while a new one is fast: below 30 kB/s for 10 s, go on
# from there on a new one (BB-195). With no progress three times, or after 30 minutes,
# it gives up.
download() {
  rm -f "$1"
  until=$((SECONDS + ${3:-1800})) stuck=0 had=0
  while [ "$stuck" -lt 3 ] && [ "$SECONDS" -lt "$until" ]; do
    curl -fsSL --connect-timeout 15 --speed-limit 30000 --speed-time 10 -C - -o "$1" "$2" && return 0
    have=$(stat -c %s "$1" 2>/dev/null || echo 0)
    if [ "$have" -gt "$had" ]; then stuck=0; else stuck=$((stuck + 1)); fi
    had=$have
    sleep "${RETRY_WAIT:-2}"
  done
  echo "install.sh: could not download ${2##*/}. Check the internet, then run the same line again." >&2
  return 1
}

# The node works without the pictures, so this never stops an install, and it does
# not run during a takeover (--configure).
icons() {
  [ "$OFFLINE" -eq 0 ] || return 0
  echo "$ICONS_SHA256  $PREFIX/iconsets.sqlite" | sha256sum --check --status 2>/dev/null && return 0
  if [ -n "$KIT" ]; then
    cp "$KIT/iconsets.sqlite" "$tmp/iconsets.sqlite" || true
  else
    download "$tmp/iconsets.sqlite" \
      "https://github.com/brian7704/OpenTAKServer-Installer/raw/$ICONS_COMMIT/iconsets.sqlite" 300 || true
  fi
  if echo "$ICONS_SHA256  $tmp/iconsets.sqlite" | sha256sum --check --status 2>/dev/null; then
    install -m 0644 "$tmp/iconsets.sqlite" "$PREFIX/iconsets.sqlite"
  else
    echo "install.sh: no marker pictures for the browser map; run this again with internet to get them" >&2
  fi
}

# Whether the gateway's certificate can stay: from this CA, good for another
# week, and for the key beside it.
gateway_cert_good() {
  pem=$OTS_HOME/ca/certs/$1/$1.pem key=$OTS_HOME/ca/certs/$1/$1.nopass.key
  [ -s "$pem" ] && [ -s "$key" ] || return 1
  openssl verify -CAfile "$OTS_HOME/ca/ca.pem" "$pem" >/dev/null 2>&1 || return 1
  openssl x509 -in "$pem" -noout -checkend 604800 >/dev/null 2>&1 || return 1
  public=$(openssl pkey -in "$key" -passin pass: -pubout 2>/dev/null) || return 1
  [ "$public" = "$(openssl x509 -in "$pem" -noout -pubkey)" ]
}

# The exit status is ignored and the files are checked instead: see where the
# host's own is made, below.
gateway_cert() {
  gateway_cert_good "$1" ||
    ots_flask ots issue-certificate "$1" >/dev/null 2>&1 || true
}
# The certificate the standby's gateway needs once it is the host. Making it
# took a Pi 4 11 s of the takeover (BB-92); the standby's copy carries this
# host's whole CA directory. The setup page names the standby mule-<index>; one
# with another name still makes its own when it takes over, and nothing is made
# for another node during a takeover.
standby_gateway() {
  [ ! -e "$CONF/role.pending" ] || return 0
  gateway_cert "gw_mule_$(python3 -c 'import sys; sys.path.insert(0,sys.argv[1]); import ftx_render; print(ftx_render.STANDBY_INDEX)' "$HERE")"
}

# Put a checked browser map archive in place. The pages already there stay until
# the new ones are unpacked and known to be ours.
install_ui() {
  echo "$2  $1" | sha256sum -c -
  stage=$(mktemp -d /var/www/html/.ftx-ui.XXXXXX)
  unzip -q "$1" -d "$stage"
  if [ ! -f "$stage/index.html" ] || [ "$(cat "$stage/.fml-local-maps" 2>/dev/null)" != "$FTX_UI_SOURCE" ]; then
    rm -rf "$stage"
    die "not an FTX browser map archive for this version"
  fi
  # Only the published build counts as installed; one given by hand is replaced
  # by the next install that has internet.
  [ "$2" != "$FTX_UI_SHA256" ] || printf '%s\n' "$FTX_UI" >"$stage/.fml-ui-version"
  chmod 0755 "$stage"
  rm -rf /var/www/html/opentakserver
  mv "$stage" /var/www/html/opentakserver
}

DEPLOYMENT='' NODE='' SECRETS='' MAPS='' LAB=0 STANDARD=0 OFFLINE=0
BROWSER_UI='' BROWSER_UI_SHA256=''
while [ $# -gt 0 ]; do
  case "$1" in
    --standard) STANDARD=1 && shift ;;
    --configure) OFFLINE=1 && shift ;;
    --deployment) DEPLOYMENT=$2 && shift 2 ;;
    --node) NODE=$2 && shift 2 ;;
    --secrets) SECRETS=$2 && shift 2 ;;
    --maps) MAPS=$2 && shift 2 ;;
    --browser-ui) BROWSER_UI=$2 && shift 2 ;;
    --browser-ui-sha256) BROWSER_UI_SHA256=$2 && shift 2 ;;
    --lab) LAB=1 && shift ;;
    *) die "unknown argument $1 (see the usage comment at the top)" ;;
  esac
done
[ "$(id -u)" -eq 0 ] || die "run as root"
# For every apt-get below: wait for dpkg's lock, 10 minutes at most (BB-196).
echo 'DPkg::Lock::Timeout "600";' >/etc/apt/apt.conf.d/90fml-ftx
if [ -n "$HALOW" ]; then
  # Wrong files stop the install here, before it changes anything.
  [ "$LAB$OFFLINE" = 00 ] || die "FML_FTX_HALOW does not go with --lab or --configure"
  HALOW=$(realpath "$HALOW")
  "$HERE/halow-hat/install-on-pi.sh" --check --folder "$HALOW"
fi
if [ -n "$BROWSER_UI" ] || [ -n "$BROWSER_UI_SHA256" ]; then
  [ -f "$BROWSER_UI" ] || die "browser UI archive missing"
  printf '%s\n' "$BROWSER_UI_SHA256" | grep -Eq '^[a-f0-9]{64}$' || die "browser UI SHA-256 required"
  BROWSER_UI=$(realpath "$BROWSER_UI")
fi
if [ "$STANDARD" -eq 1 ]; then
  # Setup mode: a placeholder deployment the wizard replaces. Its node is a
  # host on its own, with the uplink port left out of the bridge so that two
  # nodes in setup mode never meet each other's DHCP.
  install -d -m 0755 "$CONF"
  # ftx_hardware.py asks iw which adapter can make the setup Wi-Fi. A kit has
  # installed it already; with no network it goes by the parts it knows.
  if [ -z "$KIT" ] && ! command -v iw >/dev/null 2>&1; then
    apt_update || true
    # One package list a line: ftx_freeze.py reads the names from here for the kit.
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q iw ||
      printf 'iw could not be installed: going by the parts already known\n' >&2
  fi
  python3 "$HERE/ftx_setup.py" setup-mode --conf "$CONF"
fi
if [ "$STANDARD" -eq 1 ] || [ "$OFFLINE" -eq 1 ]; then
  DEPLOYMENT=$CONF/deployment.yml NODE=$CONF/node.yml
fi
if [ -z "$DEPLOYMENT" ] || [ -z "$NODE" ]; then
  die "--deployment and --node are required"
fi
DEPLOYMENT=$(realpath "$DEPLOYMENT")
NODE=$(realpath "$NODE")

# --- preflight ---------------------------------------------------------------
say "preflight"
# shellcheck source=/dev/null
. /etc/os-release
ARCH=$(uname -m)
case "$ID:$VERSION_ID:$ARCH" in
  debian:13:aarch64 | raspbian:13:aarch64 | debian:13:x86_64) ;;
  ubuntu:24.04:x86_64) [ "$LAB" -eq 1 ] || die "Ubuntu is supported for --lab only" ;;
  *) die "unsupported platform $ID $VERSION_ID $ARCH" ;;
esac
case "$ARCH" in
  aarch64)
    MARTIN_SHA256=$MARTIN_SHA256_AARCH64
    MEDIAMTX_FILE=mediamtx_v${MEDIAMTX_VERSION}_linux_arm64.tar.gz
    MEDIAMTX_SHA256=$MEDIAMTX_SHA256_AARCH64
    ;;
  x86_64)
    MARTIN_SHA256=$MARTIN_SHA256_X86_64
    MEDIAMTX_FILE=mediamtx_v${MEDIAMTX_VERSION}_linux_amd64.tar.gz
    MEDIAMTX_SHA256=$MEDIAMTX_SHA256_X86_64
    ;;
esac

if [ "$OFFLINE" -eq 0 ]; then
  # With a kit, the packages were installed from its debs/ and apt has no
  # network to update from; installing what is installed needs none.
  [ -n "$KIT" ] || apt_update
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3 python3-yaml \
    python3-venv python3-qrcode python3-pil curl ca-certificates openssl unzip nginx
fi

# The renderer refuses before anything is installed if the inputs are wrong.
# Check before copying any credentials, including on reconfiguration.
credentials=${SECRETS:-$CONF/secrets.env}
if [ -f "$credentials" ]; then
  python3 "$HERE/ftx_render.py" check --deployment "$DEPLOYMENT" --node "$NODE" --secrets "$credentials"
else
  python3 "$HERE/ftx_render.py" check --deployment "$DEPLOYMENT" --node "$NODE"
fi
ROLE=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["role"])' "$NODE")
LORA=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1])).get("lora_device") or "")' "$NODE")
# --standard installs the software of both roles on every node; the role the
# wizard picks later decides which of it runs.
SOFT_ROLE=$ROLE
[ "$STANDARD" -eq 1 ] && SOFT_ROLE=authority
[ "$OFFLINE" -eq 1 ] && [ ! -x "$PREFIX/bin/martin" ] && die "--configure needs --standard first"

# --- secrets -----------------------------------------------------------------
# Generated on the node, mode 0600. The wizard selects what each node
# receives. Treat the standby as sensitive as the host (B-26).
say "secrets"
install -d -m 0755 "$CONF"
if [ -n "$SECRETS" ] && [ "$(realpath "$SECRETS")" != "$CONF/secrets.env" ]; then
  install -m 0600 "$SECRETS" "$CONF/secrets.env"
elif [ ! -f "$CONF/secrets.env" ]; then
  [ "$ROLE" = authority ] || die "an access node needs --secrets from the authority"
  umask 077
  printf 'WIFI_PSK=%s\n' "$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 20)" \
    >"$CONF/secrets.env"
  umask 022
fi
# The 802.11s mesh links' SAE passphrase (backlog B-13), made once on the host
# and shared with approved nodes through join-secrets.env.
if [ "$ROLE" = authority ] && ! grep -q '^MESH_SAE=' "$CONF/secrets.env"; then
  # The setup page's symbols (ftx_setup.py JOIN_ALPHABET), so it can be typed
  # in a join code: 400 random bytes keep about 50 of them, 16 are used.
  keep_line "$CONF/secrets.env" MESH_SAE "$(head -c 400 /dev/urandom |
    LC_ALL=C tr -dc 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789' | head -c 16)"
fi
# The nodes' shared secret: their own LoRa channel and the TAK host's heartbeat
# key (B-26), made once on the host and shared through join-secrets.env.
if [ "$ROLE" = authority ] && ! grep -q '^NODES_KEY=' "$CONF/secrets.env"; then
  keep_line "$CONF/secrets.env" NODES_KEY "$(openssl rand -base64 32)"
fi
chmod 0600 "$CONF/secrets.env"
if [ "$ROLE" = authority ]; then
  # A password in secrets.env is a new one: the setup wizard's host page put it
  # there, or an install from before 2026-12-13 kept it there. It replaces the
  # stored one, which ots_bootstrap.py then changes from (--previous).
  if grep -q '^OTS_ADMIN_PASSWORD=' "$CONF/secrets.env" &&
    [ -f "$CONF/ots-admin.env" ] &&
    ! grep -qxF "$(grep '^OTS_ADMIN_PASSWORD=' "$CONF/secrets.env")" "$CONF/ots-admin.env"; then
    install -m 0600 "$CONF/ots-admin.env" "$CONF/ots-admin.previous"
    rm -f "$CONF/ots-admin.env"
  fi
  if [ ! -f "$CONF/ots-admin.env" ]; then
    umask 077
    if grep -q '^OTS_ADMIN_PASSWORD=' "$CONF/secrets.env"; then
      grep '^OTS_ADMIN_PASSWORD=' "$CONF/secrets.env" >"$CONF/ots-admin.env"
    else
      printf 'OTS_ADMIN_PASSWORD=%s\n' "$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 20)" \
        >"$CONF/ots-admin.env"
    fi
    umask 022
    sync "$CONF/ots-admin.env" "$CONF"
  fi
  keep_line "$CONF/secrets.env" OTS_ADMIN_PASSWORD
  chmod 0600 "$CONF/ots-admin.env"
  # The token the standby presents to fetch this host's copy (ftx_replica.py,
  # backlog B-26). Only the standby receives it in an approved join.
  grep -q '^REPLICA_TOKEN=' "$CONF/secrets.env" ||
    keep_line "$CONF/secrets.env" REPLICA_TOKEN "$(openssl rand -hex 24)"
fi

# --- the setup wizard's user and state -----------------------------------------
# ftx_setup.py runs as ftx-setup: the wizard on the host, the map sync on access
# nodes. It writes only its staging directory; ftx-maps-apply (root) installs.
id ftx-setup >/dev/null 2>&1 || useradd --system --no-create-home \
  --shell /usr/sbin/nologin ftx-setup
install -d -m 0750 -o ftx-setup -g ftx-setup "$STATE/setup" "$STATE/setup/staging"
if [ "$ROLE" = authority ]; then
  # The wizard signs in to OpenTAKServer as the administrator to add users.
  chgrp ftx-setup "$CONF/ots-admin.env"
  chmod 0640 "$CONF/ots-admin.env"
  # Host inputs for the wizard. NodeRegistry.bundle in ftx_setup.py
  # filters by assigned index before sending any join response.
  [ -e "$CONF/join-secrets.env" ] || install -m 0640 /dev/null "$CONF/join-secrets.env"
  chgrp ftx-setup "$CONF/join-secrets.env"
  chmod 0640 "$CONF/join-secrets.env"
  (
    umask 077
    grep -E '^(WIFI_PSK|MESHTASTIC_PSK|MESH_SAE|NODES_KEY|REPLICA_TOKEN|HOST_CA_PEM_B64)=' \
      "$CONF/secrets.env" >"$CONF/join-secrets.env.new" || true
  )
  swap_in "$CONF/join-secrets.env.new" "$CONF/join-secrets.env"
  # Accounts refused on the Marti API (templates/nginx-ots.conf includes it);
  # kept across reinstalls, rewritten by the wizard's root step.
  [ -e "$CONF/blocked-users.map" ] || install -m 0644 /dev/null "$CONF/blocked-users.map"
fi
# The node keeps its own copies, which the wizard's map installs rewrite. After
# the first install the wizard owns the map list, so a reinstall keeps it.
[ "$DEPLOYMENT" = "$CONF/deployment.yml" ] || python3 - "$DEPLOYMENT" "$CONF/deployment.yml" <<'PYEOF'
import sys, yaml
new = yaml.safe_load(open(sys.argv[1]))
try:
    old = yaml.safe_load(open(sys.argv[2])) or {}
except FileNotFoundError:
    old = {}
if old.get("maps"):
    new["maps"] = old["maps"]
with open(sys.argv[2], "w") as f:
    yaml.safe_dump(new, f, sort_keys=False)
PYEOF
[ "$NODE" = "$CONF/node.yml" ] || install -m 0644 "$NODE" "$CONF/node.yml"
# A node set up before the mesh radios had fixed names moves to them here; the
# names themselves change at the next start (templates/mesh-radio.link). One
# set up before node identities gets one (BB-37): its mesh addresses change at
# the next start, so a standby that takes over no longer has the host's.
[ "$LAB" -eq 1 ] || python3 - "$HERE" "$CONF/node.yml" <<'PYEOF'
import sys
from pathlib import Path

import yaml

sys.path.insert(0, sys.argv[1])
import ftx_render
from ftx_durable import publish_record

path = Path(sys.argv[2])
node = yaml.safe_load(path.read_text(encoding="utf-8"))
pinned = ftx_render.with_identity(ftx_render.pin_mesh_links(node))
if pinned != node:
    publish_record(path, yaml.safe_dump(pinned, sort_keys=False), public=True)
PYEOF
chmod 0644 "$CONF/deployment.yml"

# --- Meshtastic radio (backlog B-16) -----------------------------------------
# On the setup page's path, the node's own radio, plugged in by USB before
# setup, is found and set to the exercise's channel, so nobody types a key
# into the Meshtastic app; it then becomes this node's gateway radio. On the
# host, the channel is also written as the apps' share link for the wizard's
# QR code (ftx_radio.py).
# Not in setup mode (--standard --configure, after ftx_teardown.py): a radio
# plugged in then would be set to the placeholder deployment's channel.
if [ "$OFFLINE" -eq 1 ] && [ "$STANDARD" -eq 0 ] && [ -x "$PREFIX/gw-venv/bin/python" ]; then
  if [ -z "$LORA" ] && [ "$LAB" -eq 0 ]; then
    LORA=$("$PREFIX/gw-venv/bin/python" "$HERE/ftx_radio.py" detect --conf "$CONF" || true)
    if [ -n "$LORA" ]; then say "radio $LORA set up for this exercise"; fi
  fi
  if [ "$ROLE" = authority ]; then
    install -m 0640 -g ftx-setup /dev/null "$CONF/meshtastic-url.txt"
    "$PREFIX/gw-venv/bin/python" "$HERE/ftx_radio.py" url --conf "$CONF" \
      >"$CONF/meshtastic-url.txt" || true
  fi
fi

# --- this node's own name lookups ----------------------------------------------
# dnsmasq answers for phones. The node itself asks whatever /etc/resolv.conf
# names, which is nothing or the internet's resolver, so its own checks, the
# standby's copy and the Wi-Fi password could not find ots.<domain> (virtual
# node, 2026-12-18).
[ "$LAB" -eq 1 ] || python3 - "$HERE" "$CONF" /etc/hosts <<'PYEOF'
import sys
from pathlib import Path
import yaml
sys.path.insert(0, sys.argv[1])
import ftx_render
from ftx_durable import publish_record
conf, hosts = Path(sys.argv[2]), Path(sys.argv[3])
deployment, node = (
    yaml.safe_load((conf / name).read_text(encoding="utf-8"))
    for name in ("deployment.yml", "node.yml")
)
old = hosts.read_text(encoding="utf-8") if hosts.exists() else ""
names = ftx_render.service_names(
    deployment["domain"], ftx_render.resolve_node(deployment, node)
)
new = ftx_render.hosts_file(old, names)
if new != old:
    publish_record(hosts, new, public=True)
PYEOF
# What a new node copied in setup mode is its own empty server. As standby it
# would have taken over with that: no accounts, another CA.
if [ -f "$CONF/configure.installing" ]; then
  rm -rf "$STATE/replica"
fi
# --- maps and Martin ---------------------------------------------------------
say "Martin $MARTIN_VERSION and maps"
install -d "$PREFIX/bin" "$STATE/maps" "$STATE/www"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if ! "$PREFIX/bin/martin" --version 2>/dev/null | grep -q "$MARTIN_VERSION"; then
  if [ -n "$KIT" ]; then
    cp "$KIT/martin-$ARCH-unknown-linux-gnu.tar.gz" "$tmp/martin.tgz"
  else
    download "$tmp/martin.tgz" \
      "https://github.com/maplibre/martin/releases/download/martin-v$MARTIN_VERSION/martin-$ARCH-unknown-linux-gnu.tar.gz"
  fi
  echo "$MARTIN_SHA256  $tmp/martin.tgz" | sha256sum -c -
  tar -xzf "$tmp/martin.tgz" -C "$tmp" martin
  install -m 0755 "$tmp/martin" "$PREFIX/bin/martin"
fi
if [ "$("$PREFIX/bin/mediamtx" --version 2>/dev/null)" != "v$MEDIAMTX_VERSION" ]; then
  if [ -n "$KIT" ]; then
    cp "$KIT/$MEDIAMTX_FILE" "$tmp/mediamtx.tgz"
  else
    download "$tmp/mediamtx.tgz" \
      "https://github.com/bluenviron/mediamtx/releases/download/v$MEDIAMTX_VERSION/$MEDIAMTX_FILE"
  fi
  echo "$MEDIAMTX_SHA256  $tmp/mediamtx.tgz" | sha256sum -c -
  tar -xzf "$tmp/mediamtx.tgz" -C "$tmp" mediamtx
  install -m 0755 "$tmp/mediamtx" "$PREFIX/bin/mediamtx"
fi
icons
if [ -n "$MAPS" ]; then
  for f in "$MAPS"/*.mbtiles; do
    [ -e "$f" ] || continue
    python3 "$REPO/tools/ftx-mbtiles.py" validate "$f"
    install -m 0644 "$f" "$STATE/maps/"
  done
fi

# --- OpenTAKServer (authority only) -----------------------------------------
if [ "$SOFT_ROLE" = authority ]; then
  say "OpenTAKServer $OTS_VERSION"
  if [ "$OFFLINE" -eq 0 ]; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q postgresql postgis \
      rabbitmq-server python3-dev gcc libnginx-mod-stream
    PG=$(pg_config --version | grep -oE '[0-9]+' | head -1)
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q "postgresql-$PG-postgis-3"
  fi
  PG=$(pg_config --version | grep -oE '[0-9]+' | head -1)
  id ots >/dev/null 2>&1 || useradd --system --home-dir "$OTS_HOME" --create-home \
    --shell /usr/sbin/nologin ots
  if [ "$OFFLINE" -eq 0 ]; then
    python3 -m venv "$PREFIX/ots-venv"
    # Every package pinned by version and hash (requirements-ots.txt; Program
    # Owner, 2026-12-18), so each node gets the code the lab ran. pip install
    # --help: "--no-index  Ignore package index (only looking at --find-links
    # URLs instead)."
    if [ -n "$KIT" ]; then
      "$PREFIX/ots-venv/bin/pip" install -q --no-index --find-links "$KIT/wheels" \
        -r "$HERE/requirements-ots.txt"
    else
      "$PREFIX/ots-venv/bin/pip" install -q --upgrade pip
      "$PREFIX/ots-venv/bin/pip" install -q -r "$HERE/requirements-ots.txt"
    fi
  fi

  if [ ! -f "$CONF/ots.env" ]; then
    umask 077
    {
      printf 'OTS_DATA_FOLDER=%s\n' "$OTS_HOME"
      printf 'OTS_CA_PASSWORD=%s\n' "$(openssl rand -hex 16)"
      printf 'SQLALCHEMY_DATABASE_URI=postgresql+psycopg://ots:%s@127.0.0.1/ots\n' \
        "$(openssl rand -hex 16)"
    } >"$CONF/ots.env"
    umask 022
  fi
  chown root:ots "$CONF/ots.env"
  chmod 0640 "$CONF/ots.env"

  if [ "$LAB" -eq 1 ] && ! pg_lsclusters -h | grep -q online; then
    pg_ctlcluster "$PG" main start
  fi
  [ "$LAB" -eq 1 ] || ots_database_up
  ots_database "$CONF/ots.env"

  # RabbitMQ is OpenTAKServer's internal bus; nothing on the Wi-Fi may reach it.
  # rabbitmq-env.conf(5): NODE_IP_ADDRESS binds AMQP and ERL_EPMD_ADDRESS the
  # port mapper; the Erlang kernel's inet_dist_use_interface binds the
  # distribution port (25672). All three default to every interface.
  # NODENAME: rabbitmqctl contacts the broker by its node name, which defaults
  # to the host name. Debian maps that to 127.0.1.1, where nothing listens, so
  # every rabbitmqctl call failed, ftx_teardown.py's and the unit's own clean
  # stop included (seen on a Pi 4, 2026-12-18).
  for kv in NODE_IP_ADDRESS=127.0.0.1 ERL_EPMD_ADDRESS=127.0.0.1 \
    NODENAME=rabbit@localhost \
    'SERVER_ADDITIONAL_ERL_ARGS="-kernel inet_dist_use_interface {127,0,0,1}"'; do
    grep -qx "$kv" /etc/rabbitmq/rabbitmq-env.conf 2>/dev/null ||
      printf '%s\n' "$kv" >>/etc/rabbitmq/rabbitmq-env.conf
  done
  if [ "$LAB" -eq 1 ]; then
    pgrep -x beam.smp >/dev/null || (runuser -u rabbitmq -- rabbitmq-server -detached && sleep 8)
  else
    ots_bus
  fi
  ots_queue_limit

  # The installer's own steps, from site-packages/opentakserver as upstream's
  # debian_installer.sh runs them, as the ots user with the generated secrets.
  # Looked up, not imported: loading OpenTAKServer took 9 s of a takeover (BB-94).
  site=$("$PREFIX/ots-venv/bin/python" -c 'import importlib.util as u; print(u.find_spec("opentakserver").submodule_search_locations[0])')
  # Narrow opt-in adapter; installed locally, no extra service or dependency.
  install -m 0644 "$HERE/ftx_browser_position.py" "$site/ftx_browser_position.py"
  # Reports a callsign a second device tries to use, which OTS 1.8.4 drops
  # silently (Program Owner, 2026-12-18); the status and setup pages read it.
  install -m 0644 "$HERE/ftx_callsign.py" "$site/ftx_callsign.py"
  # Keeps the EUD handler's broker calls on the broker loop's thread, where
  # pika requires them; phones went silent after reconnecting without it.
  install -m 0644 "$HERE/ftx_channel.py" "$site/ftx_channel.py"
  install -m 0644 "$HERE/ftx_warm.py" "$site/ftx_warm.py"
  # Shows a joining phone who is there, and notices one that goes out of range.
  install -m 0644 "$HERE/ftx_presence.py" "$site/ftx_presence.py"
  install -m 0644 "$HERE/ftx_chats.py" "$site/ftx_chats.py"
  # The administrator's starting points, for every phone.
  install -m 0644 "$HERE/ftx_start_points.py" "$site/ftx_start_points.py"
  # The setup page writes the list there and OpenTAKServer reads it.
  install -d -m 2750 -o ftx-setup -g ots "$STATE/start"
  # Shares an edited team point with everyone, without a Send (BB-82).
  install -m 0644 "$HERE/ftx_team_points.py" "$site/ftx_team_points.py"
  # Set-group-ID: the report OpenTAKServer writes there as ots takes the
  # directory's group, so the setup page can read it.
  install -d -m 2750 -o ots -g ftx-setup "$STATE/ots-reports"
  ots_patch
  ots_flask() {
    # The secrets reach flask through the environment file the units use, read
    # by the ots user itself, so they never appear on a command line.
    (cd "$site" && runuser -u ots -- sh -c \
      'set -a; . /etc/fml-ftx/ots.env; set +a; exec "$0" "$@"' \
      "$PREFIX/ots-venv/bin/flask" "$@")
  }
  ots_steps
  # The web server's own certificate, for ots.<domain>: OpenTAKServer issues its
  # certificate for "opentakserver", so every check against the service name
  # fails. The standby's copy and the nodes' Wi-Fi password both need that
  # check, and a host set up from the page had no certificate that passes it
  # (virtual nodes, 2026-12-18). Same exercise CA; no phone trusts more than
  # before. A standby that takes over brings the host's. It lasts 90 days, so
  # every install renews it when it is missing, wrong or near its end.
  web_host=$(python3 -c 'import sys,yaml; print("ots."+yaml.safe_load(open(sys.argv[1]))["domain"])' "$CONF/deployment.yml")
  # openssl reads the CA key's passphrase from stdin, never from argv.
  if sed -n 's/^OTS_CA_PASSWORD=//p' "$CONF/ots.env" |
    sh "$HERE/ftx-browser-tls.sh" renew "$OTS_HOME/ca" "$web_host" 2>"$tmp/tls.log"; then
    say "web certificate good for $web_host"
  else
    say "web certificate not made; the standby cannot copy this host"
    cat "$tmp/tls.log" >&2
  fi
  # The TAK ports' certificate too, for the same name (BB-56).
  tak_host=$(python3 -c 'import sys,yaml; print("ots."+yaml.safe_load(open(sys.argv[1]))["domain"])' "$CONF/deployment.yml")
  if ! sed -n 's/^OTS_CA_PASSWORD=//p' "$CONF/ots.env" |
    sh "$HERE/ftx-browser-tls.sh" tak "$OTS_HOME/ca" "$tak_host" 2>"$tmp/tak-tls.log"; then
    say "TAK certificate not renewed; phones may refuse to connect"
    cat "$tmp/tak-tls.log" >&2
  fi
  if [ "$ROLE" = authority ]; then
    # B-26: keep the public CA with this host's own replica token too.
    # A returning host keeps secrets.env when it becomes the standby.
    host_ca=$(base64 -w0 "$OTS_HOME/ca/ca.pem")
    [ -n "$host_ca" ] || die "the host CA is empty"
    keep_line "$CONF/secrets.env" HOST_CA_PEM_B64 "$host_ca"
    keep_line "$CONF/join-secrets.env" HOST_CA_PEM_B64 "$host_ca"
    # The public certificate, for an ATAK that has never seen this host.
    python3 "$HERE/ftx_trust.py" "$OTS_HOME/ca/ca.pem" "$web_host" "$STATE/www/mule.zip" ||
      say "no quick way in for ATAK; its page still has the longer steps"
  fi

  say "browser map $FTX_UI"
  ui=/var/www/html/opentakserver
  if [ -n "$BROWSER_UI" ]; then
    # A build supplied by hand, for a test or a node with no internet.
    install_ui "$BROWSER_UI" "$BROWSER_UI_SHA256"
  elif [ "$(cat "$ui/.fml-ui-version" 2>/dev/null)" = "$FTX_UI" ]; then
    : # already here
  elif [ -n "$KIT" ]; then
    install_ui "$KIT/$FTX_UI.zip" "$FTX_UI_SHA256"
  elif [ "$OFFLINE" -eq 0 ]; then
    download "$tmp/ui.zip" "$FTX_UI_URL/$FTX_UI/$FTX_UI.zip"
    install_ui "$tmp/ui.zip" "$FTX_UI_SHA256"
  elif [ -f "$ui/index.html" ]; then
    # A takeover or a change of settings must not stop for this.
    say "keeping the browser map already here; $FTX_UI needs internet or --browser-ui"
  else
    die "UI not staged; provision before offline configure"
  fi

  if [ -n "$LORA" ]; then
    # The gateway is an OpenTAKServer client with its own certificate.
    # OpenTAKServer 1.8.4's issue-certificate writes the key and certificate,
    # then fails building a data package zip outside a request context
    # (certificate_authority.py generate_zip reads request.url_root). The
    # files are what the gateway needs, so the exit status is ignored and the
    # files are checked instead. Recorded in VERIFICATION-AND-BACKLOG.md.
    # Underscores: OpenTAKServer refuses hyphens in the user name the
    # certificate's common name must match.
    gwname="gw_$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["name"].replace("-", "_"))' "$NODE")"
    gateway_cert "$gwname"
    for f in "$gwname.pem" "$gwname.nopass.key"; do
      [ -s "$OTS_HOME/ca/certs/$gwname/$f" ] || die "gateway certificate $f was not issued"
    done
    standby_gateway
  fi
  # Only now, after the CA, the server and the gateway have their 10 years:
  # the participants' certificate lifetime the host page chose (ots_config.py).
  days=none
  if [ -n "$DEPLOYMENT" ] && [ -f "$DEPLOYMENT" ]; then
    days=$(python3 -c 'import sys,yaml; print((yaml.safe_load(open(sys.argv[1])).get("tak") or {}).get("certificate_days", "none"))' "$DEPLOYMENT")
  fi
  python3 "$HERE/ots_config.py" "$OTS_HOME/config.yml" --certificate-days "$days"
elif [ -n "$BROWSER_UI" ]; then
  # The standby serves these pages from its own card after a takeover, which
  # brings no newer ones (BB-190).
  say "browser map $FTX_UI, for a takeover"
  install_ui "$BROWSER_UI" "$BROWSER_UI_SHA256"
fi

# --- LoRa gateway ------------------------------------------------------------
if [ -n "$LORA" ] || [ "$STANDARD" -eq 1 ]; then
  say "LoRa gateway"
  id ftx-gw >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin \
    --groups dialout ftx-gw
  if [ "$OFFLINE" -eq 0 ]; then
    python3 -m venv "$PREFIX/gw-venv"
    # The same version-pinned lock the LoRa bench installs (tools/install-deps.sh).
    if [ -n "$KIT" ]; then
      "$PREFIX/gw-venv/bin/pip" install -q --no-index --find-links "$KIT/wheels-lora" \
        -r "$REPO/tools/requirements-lora.txt" "pytak==$PYTAK_VERSION"
    else
      "$PREFIX/gw-venv/bin/pip" install -q -r "$REPO/tools/requirements-lora.txt"
      "$PREFIX/gw-venv/bin/pip" install -q "pytak==$PYTAK_VERSION"
    fi
  fi
  install -d -m 0750 -o root -g ftx-gw "$CONF/gw"
  # The gateway's own state on every node: the heartbeat counters (B-26), and
  # on the host the TAK users heard on LoRa.
  install -d -m 0755 -o ftx-gw -g ftx-gw /var/lib/fml-ftx/gw
  if [ "$ROLE" = authority ]; then
    # Radios refused from the setup wizard, and the gateway's list of TAK users
    # heard on LoRa that the wizard shows (backlog B-18).
    [ -e "$CONF/refused-radios.txt" ] || install -m 0644 /dev/null "$CONF/refused-radios.txt"
  fi
  if [ "$ROLE" = authority ] && [ -n "$LORA" ]; then
    # The certificate exists only when a radio does (issued above). The
    # standard install on a node with no radio yet has neither; failing here
    # stopped every fresh node before setup mode (audit, 2026-12-14).
    certdir="$OTS_HOME/ca/certs/$gwname"
    install -m 0640 -g ftx-gw "$certdir/$gwname.pem" "$CONF/gw/gw.pem"
    install -m 0640 -g ftx-gw "$certdir/$gwname.nopass.key" "$CONF/gw/gw.key"
    install -m 0644 "$OTS_HOME/ca/ca.pem" "$CONF/gw/ca.pem"
  fi
  # An access node's gateway needs no certificate: it uses ATAK multicast on
  # this node's own network and relays only while the authority is unreachable
  # (docs/experiments/ftx-2027-iec/INITIAL-CAPABILITY.md section 5).
fi

# --- the repository subset the node runs -------------------------------------
say "node software"
install -d "$PREFIX/repo"
# regions/: the setup page's own configure step runs install.sh from this
# copy, and the renderer reads the region profile from it; without it every
# node set up from the page stopped at preflight (lab, 2026-12-14).
# The setup page's configure step runs this script from that copy itself, and
# copying it onto itself failed ("are the same file"), stopping every node set
# up from the page (lab, 2026-12-14).
if [ "$REPO" != "$(realpath "$PREFIX/repo" 2>/dev/null || true)" ]; then
  for d in mule os/ftx-2027-iec regions test/bench tools; do
    install -d "$PREFIX/repo/$d"
    cp -a "$REPO/$d/." "$PREFIX/repo/$d/"
  done
  # On the card before anything uses it: this copy is what repairs a node whose power
  # fails later on. sync(1), -f: "sync the file systems that contain the files".
  sync -f "$PREFIX/repo"
  # Only a copy from a source tree changes what is installed. The configure
  # step runs from the installed copy, which has no git history, and wrote
  # "unknown" over the commit on a Pi (2026-12-18).
  git -C "$REPO" rev-parse HEAD >"$PREFIX/repo/COMMIT" 2>/dev/null || echo unknown >"$PREFIX/repo/COMMIT"
fi
install -m 0755 "$HERE/ftx_status.py" "$PREFIX/ftx_status.py"
install -m 0755 "$HERE/ftx_heal.py" "$PREFIX/ftx_heal.py"
install -m 0755 "$HERE/ftx_clock.py" "$PREFIX/ftx_clock.py"
install -m 0755 "$HERE/ftx_heat.py" "$PREFIX/ftx_heat.py"

# --- render and apply ---------------------------------------------------------
bus_down_early
say "render configuration"
render=$(mktemp -d)
# A joining node gets the host's list of maps before it has the files (BB-112).
python3 "$HERE/ftx_setup.py" maps-here --tools "$REPO/tools"
python3 "$HERE/ftx_render.py" render --deployment "$CONF/deployment.yml" --node "$CONF/node.yml" \
  --secrets "$CONF/secrets.env" --out "$render" --maps-dir "$STATE/maps" >/dev/null
# Select the optional browser leaf only after validating its chain, hostname
# and matching key. The default snippet still preserves native behavior.
# The leaf is inside the existing replicated OTS CA directory, so promotion
# can select it without issuing another certificate or reaching the internet.
if [ "$ROLE" = authority ] && [ -d "$OTS_HOME/ca/ftx-browser" ]; then
  browser_host=$(python3 -c 'import sys,yaml; print("ots."+yaml.safe_load(open(sys.argv[1]))["domain"])' "$CONF/deployment.yml")
  browser_snippet="$render/etc/nginx/snippets/ftx-browser-tls.conf"
  if sh "$HERE/ftx-browser-tls.sh" select "$OTS_HOME/ca" "$browser_host" >"$browser_snippet.new"; then
    mv "$browser_snippet.new" "$browser_snippet"
  else
    rm -f "$browser_snippet.new"
    say "browser TLS leaf invalid; retaining existing OTS certificate (not browser-trusted)"
  fi
fi
# File by file, with explicit modes. Never copy the render root itself: it is a
# mktemp directory (mode 0700), and copying it onto / with its metadata made /
# unreadable to every non-root user in the first laboratory run (2026-12-13).
if [ -e "$CONF/role.pending" ]; then
  # Do not touch the startup guards during the transition they protect.
  for guard in "$render"/etc/systemd/system/*.service.d/ftx-role.conf; do
    [ -e "$guard" ] || continue
    cmp -s "$guard" "${guard#"$render"}" || die "missing or changed role guard"
    rm -f "$guard"
  done
fi
publish_rendered "$render" /
drop_standby "$render/etc/systemd/system" /etc/systemd/system
rm -rf "$render"
# maps/manifest.json: what access nodes copy from the host.
python3 "$HERE/ftx_setup.py" manifest --tools "$REPO/tools"
# The places page keeps the wording of the version that wrote it (BB-101).
python3 "$HERE/ftx_places.py" refresh
# Earlier builds of this track installed OpenTAKServer's plain-TCP CoT handler
# (port 8088, no authentication). Remove it from a node installed by one.
if [ -f /etc/systemd/system/eud_handler.service ] &&
  grep -q 'ftx_render.py' /etc/systemd/system/eud_handler.service; then
  [ "$LAB" -eq 1 ] || systemctl disable --no-reload --now eud_handler.service || true
  rm -f /etc/systemd/system/eud_handler.service
fi
# The directory is world-readable on purpose: Martin's unprivileged user reads
# martin.yaml from it. The secret files inside carry their own modes (0600, or
# 0640 group ots), and the gateway's key sits in gw/, mode 0750 group ftx-gw.
chmod 0755 "$CONF"
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/ftx-portal /etc/nginx/sites-enabled/ftx-portal
if [ "$ROLE" = authority ]; then
  ln -sf /etc/nginx/sites-available/ftx-ots /etc/nginx/sites-enabled/ftx-ots
else
  # Access nodes must not retain the authority listener or its bootstrap gate.
  rm -f /etc/nginx/sites-enabled/ftx-ots
  rm -f /etc/systemd/system/nginx.service.d/ftx-bootstrap.conf
  # Nor the host's start-up gate on DHCP and the web server (BB-37): an access
  # node serves its own slice at once. The gate itself goes once disabled.
  rm -f /etc/systemd/system/*.service.d/ftx-host-gate.conf
fi

if [ "$LAB" -eq 1 ]; then
  say "lab install complete: nothing enabled at boot, host network untouched"
  printf 'Start the services with test/ftx-2027-iec/lab-up.sh\n'
  exit 0
fi

say "network and services"
[ "$OFFLINE" -eq 1 ] ||
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q hostapd dnsmasq rfkill iw chrony \
    wpasupplicant batctl iproute2 nftables usbmuxd avahi-daemon mumble-server
no_cloud_init
# Keep NetworkManager (Raspberry Pi OS default) off the interfaces networkd owns.
if [ -d /etc/NetworkManager/conf.d ]; then
  cat >/etc/NetworkManager/conf.d/ftx-unmanaged.conf <<EOF
[keyfile]
$(python3 -c 'import sys,yaml; sys.path.insert(0,sys.argv[1]); import ftx_render as r; print(r.unmanaged_devices(yaml.safe_load(open(sys.argv[2]))))' "$HERE" "$CONF/node.yml")
EOF
  systemctl reload NetworkManager || true
fi
systemctl disable --no-reload --now hostapd.service 2>/dev/null || true
# ATAK voice (ftx_voice.py, B-44): ftx-voice.service runs the Mumble server itself,
# only while the administrator has ATAK voice on. The package's own service would
# listen on every address with its own settings.
systemctl disable --no-reload --now mumble-server.service 2>/dev/null || true
# network-online.target holds back DHCP and the web server. NetworkManager's
# part of it waits 60 s for an address on a cable to another new node, where
# nobody gives one: no address for phones in the first minute (virtual node,
# 2026-12-18). networkd's own wait, for br0, stays.
units_off NetworkManager-wait-online.service
units_on systemd-networkd
# The hardware watchdog drop-in (system.conf.d/50-ftx-watchdog.conf) is read
# by the manager itself, not by daemon-reload; it is certain from the next boot,
# and daemon-reexec ("Reexecute the systemd manager", systemctl(1)) is asked to
# pick it up now. Owner test O-21 reads the value back.
# --configure restarts the node, which reads it all.
if [ "$OFFLINE" -eq 0 ]; then
  systemctl daemon-reexec
  systemctl daemon-reload
fi
units="systemd-networkd ftx-hostapd ftx-ap-health.timer ftx-go ftx-video ftx-voice dnsmasq ftx-leases ftx-web-name nginx chrony ftx-martin ftx-closeup ftx-status.timer ftx-clock-save.timer ftx-heat.timer ftx-wan.timer fml-reset ftx-mesh.timer ftx-where.timer ftx-maps-apply.path"
if [ "$ROLE" = authority ]; then
  units="$units opentakserver cot_parser eud_handler_ssl ftx-ots-bootstrap ftx-start-points.path ftx-start-points ftx-setup ftx-operations ftx-heal.timer ftx-clock.timer ftx-replica-export.timer ftx-join-copy.path ftx-failover.timer ftx-host-gate ftx-peer"
else
  units="$units ftx-map-sync.timer ftx-ap-sync.timer"
  # The standby node keeps a copy of the host (ftx_render.STANDBY_INDEX, B-26).
  if [ -f /etc/systemd/system/ftx-replica-pull.timer ]; then
    units="$units ftx-replica-pull.timer ftx-failover.timer"
  fi
fi
if [ "$ROLE" = authority ]; then
  # A standby that took over as host stops fetching a copy, or maps, of itself.
  units_off ftx-map-sync.timer
  if [ -L /etc/NetworkManager/dispatcher.d/20-chrony-onoffline ]; then
    rm -f /etc/NetworkManager/dispatcher.d/20-chrony-onoffline
  fi
  units_off ftx-replica-pull.timer
  units_off ftx-ap-sync.timer
fi
[ -n "$LORA" ] && units="$units ftx-lora-gw"
# The bridge rules for the phones' Wi-Fi (templates/bridge-filter.nft, B-25), and
# mule.local for this node's own phones (templates/avahi-daemon.conf). A node set
# up from the offline kit before avahi-daemon was in it has no mule.local until
# the next install with the internet; it says so rather than failing.
units="$units ftx-bridge-filter"
if [ -e /usr/lib/systemd/system/avahi-daemon.service ] ||
  [ -e /lib/systemd/system/avahi-daemon.service ]; then
  units="$units avahi-daemon"
else
  say "avahi-daemon is not installed: phones that look mule.local up by multicast DNS cannot open it on this node"
fi
# Each radio mesh link's association, by the distribution's own template unit
# (os/config/systemd-units.template); ftx_mesh.py adds the link to bat0 once it
# has joined (B-13).
# Read before the loop: a command that fails inside a for list does not stop
# the script, and the cleanup below would then remove every link's files.
mesh_links=$(python3 -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1])).get("mesh_links", [])))' "$CONF/node.json")
for m in $mesh_links; do
  units="$units wpa_supplicant@$m"
  # Started again when its radio comes back: the rendered ftx-device.conf
  # stops it when the radio goes. This is the link systemctl enable makes for
  # WantedBy=; systemctl add-wants refuses a device that is not plugged in.
  install -d "/etc/systemd/system/sys-subsystem-net-devices-$m.device.wants"
  ln -sfn /usr/lib/systemd/system/wpa_supplicant@.service \
    "/etc/systemd/system/sys-subsystem-net-devices-$m.device.wants/wpa_supplicant@$m.service"
done
if [ "$ROLE" != authority ]; then
  # chrony's NetworkManager script marks a time source offline while no route
  # leads to it. Without a cable it ran before br0 had its address, and nothing
  # ran it again: the node never asked the host for the time (BB-51). A link to
  # /dev/null in /etc masks it; chrony then keeps asking by itself.
  install -d /etc/NetworkManager/dispatcher.d
  ln -sfn /dev/null /etc/NetworkManager/dispatcher.d/20-chrony-onoffline
  chronyc online >/dev/null 2>&1 || true
  # A node that ran as host before (setup mode, or a changed role) stops the
  # TAK server and the wizard: only the host runs them.
  for u in opentakserver cot_parser eud_handler_ssl ftx-ots-bootstrap ftx-start-points.path ftx-start-points ftx-setup ftx-operations ftx-heal.timer ftx-clock.timer ftx-replica-export.timer ftx-join-copy.path ftx-host-gate ftx-peer; do
    units_off "$u"
  done
  rm -f /etc/systemd/system/ftx-host-gate.service /etc/systemd/system/ftx-peer.service
fi
# A radio that changed its name, or is no longer a mesh link, leaves nothing
# behind that would claim an interface under the old one.
for old in /etc/systemd/network/15-ftx-mesh-*.network; do
  [ -e "$old" ] || continue
  m=${old##*/15-ftx-mesh-} m=${m%.network}
  case " $units " in *" wpa_supplicant@$m "*) continue ;; esac
  units_off "wpa_supplicant@$m"
  rm -f "$old" "/etc/wpa_supplicant/wpa_supplicant-$m.conf"
  rm -rf "/etc/systemd/system/wpa_supplicant@$m.service.d"
  rm -f "/etc/systemd/system/sys-subsystem-net-devices-$m.device.wants/wpa_supplicant@$m.service"
done
# With no adapter for it, the access point would only wait for one and fail.
[ ! -s "$CONF/no-setup-wifi.txt" ] || units=$(printf '%s' "$units" | sed 's/ ftx-hostapd / /')
# Word splitting is intended: units_on takes a unit list.
# shellcheck disable=SC2086
units_on $units
HALOW_FAILED=0
if [ -n "$HALOW" ]; then
  # Last, so nothing about the start changes if anything above failed. A failure here
  # is told at the end: the node is installed, and its Wi-Fi details still have to be read.
  COUNTRY=$(python3 -c 'import sys,yaml; sys.path.insert(0,sys.argv[1]); import ftx_render; print(ftx_render.load_region(yaml.safe_load(open(sys.argv[2]))["region"])["region"]["country_code"])' "$HERE" "$DEPLOYMENT")
  "$HERE/halow-hat/install-on-pi.sh" --folder "$HALOW" --country "$COUNTRY" || HALOW_FAILED=1
fi
if [ "$STANDARD" -eq 1 ]; then
  say "installed in setup mode"
fi
if [ "$STANDARD" -eq 1 ] && [ -s "$CONF/no-setup-wifi.txt" ]; then
  # B-28: without this the installer named a Wi-Fi that nothing makes.
  printf '%s\n' "$(cat "$CONF/no-setup-wifi.txt")"
  printf 'So this node has no setup Wi-Fi. After a reboot, use one of these:\n'
  printf '  Plug in an adapter that can make one, and run this install again.\n'
  printf '  On this node, open https://10.78.0.1/setup/\n'
  printf '  From a computer on the same network: ssh -L 9443:10.78.0.1:443 USER@THIS-NODE\n'
  printf '  and open https://localhost:9443/setup/ there.\n'
elif [ "$STANDARD" -eq 1 ]; then
  printf 'After a reboot, join the Wi-Fi below and open https://mule.local/setup/\n'
  [ ! -e "$CONF/ap-open" ] ||
    printf 'It is OPEN until you set its password there: do that first, at once.\n'
  sed -n 's/^SETUP_/  /p' "$CONF/setup-wifi.txt"
fi
if [ "$OFFLINE" -eq 1 ]; then
  # The setup wizard started this, or ftx_teardown.py with --standard: restart
  # into the chosen role or into setup mode.
  if [ -f "$CONF/configure.installing" ]; then
    # A cut before this point requires review before replaying the installer.
    sync
    rm -f "$CONF/configure.installing"
    sync
  fi
  # The reset after a lost mule is done once this is on the disk; until then
  # fml-reset.service does it all again at the next start.
  if [ -f /etc/fml-ftx-reset/wanted.json ]; then
    sync
    rm -f /etc/fml-ftx-reset/wanted.json
    sync
  fi
  # Persist the completed install before allowing reconciliation on a new boot.
  if [ -f "$CONF/role.pending" ]; then
    sync
    python3 "$HERE/ftx_replica.py" installed-role
  fi
  say "configured as $ROLE; restarting"
  systemctl reboot
  exit 0
fi
[ "$HALOW_FAILED" -eq 0 ] ||
  die "the node is installed, but HaLow is not, and it starts on the stock kernel: fix the cause above, then run this again"
say "installed; reboot to bring the access point up"
