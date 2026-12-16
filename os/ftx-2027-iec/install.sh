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
#                 node broadcasts a setup Wi-Fi printed at the end and the setup
#                 wizard picks TAK host or client (backlog B-16, in progress).
#   --configure   apply the files the setup wizard wrote in /etc/fml-ftx. Needs
#                 no internet: it downloads nothing, so --standard comes first.
#                 With --standard as well: back into setup mode with no
#                 internet, as ftx_teardown.py runs it after an exercise.
#
#   --deployment  the deployment file every node shares (examples/deployment.yml)
#   --node        this node's file (examples/nodes/mule-a.yml)
#   --secrets     an existing secrets.env to reuse. It holds only the Wi-Fi
#                 passphrase. An access node needs the authority's, so every
#                 node broadcasts the same one. The authority generates one
#                 when this is omitted.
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
OTS_UI_VERSION=1.8.2
OTS_UI_SHA256=1978133347ff92a7ef3c4ad8fba62683417729e50a8a75f7136d636a0656322c
MARTIN_VERSION=2.1.0
MARTIN_SHA256_X86_64=180a590355aae41814fdac53e352a99127c5828fd6ca587089b9a3cfcf3e1744
MARTIN_SHA256_AARCH64=bdef9aeada6fe20965e3dc2007265e18bca81761c2147dc391c6fd46f7fd1007
PYTAK_VERSION=7.6.1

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
if [ -n "$BROWSER_UI" ] || [ -n "$BROWSER_UI_SHA256" ]; then
  [ -f "$BROWSER_UI" ] || die "browser UI archive missing"
  printf '%s\n' "$BROWSER_UI_SHA256" | grep -Eq '^[a-f0-9]{64}
if [ "$STANDARD" -eq 1 ]; then
  # Setup mode: a placeholder deployment the wizard replaces. Its node is a
  # host on its own, with the uplink port left out of the bridge so that two
  # nodes in setup mode never meet each other's DHCP.
  install -d -m 0755 "$CONF"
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
  aarch64) MARTIN_SHA256=$MARTIN_SHA256_AARCH64 ;;
  x86_64) MARTIN_SHA256=$MARTIN_SHA256_X86_64 ;;
esac

if [ "$OFFLINE" -eq 0 ]; then
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3 python3-yaml \
    python3-venv python3-qrcode curl ca-certificates openssl unzip nginx
fi

# The renderer refuses before anything is installed if the inputs are wrong.
python3 "$HERE/ftx_render.py" check --deployment "$DEPLOYMENT" --node "$NODE"
ROLE=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["role"])' "$NODE")
LORA=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1])).get("lora_device") or "")' "$NODE")
# --standard installs the software of both roles on every node; the role the
# wizard picks later decides which of it runs.
SOFT_ROLE=$ROLE
[ "$STANDARD" -eq 1 ] && SOFT_ROLE=authority
[ "$OFFLINE" -eq 1 ] && [ ! -x "$PREFIX/bin/martin" ] && die "--configure needs --standard first"

# --- secrets -----------------------------------------------------------------
# Generated on the node, mode 0600, never in the repository. secrets.env holds
# only the Wi-Fi passphrase and is the one file copied to access nodes; the
# administrator password (ots-admin.env) and OpenTAKServer's own secrets
# (ots.env) never leave the authority.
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
  printf 'MESH_SAE=%s\n' "$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 16)" \
    >>"$CONF/secrets.env"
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
  fi
  sed -i '/^OTS_ADMIN_PASSWORD=/d' "$CONF/secrets.env"
  chmod 0600 "$CONF/ots-admin.env"
  # The token the standby presents to fetch this host's copy (ftx_replica.py,
  # backlog B-26). Shared with approved nodes through join-secrets.env.
  grep -q '^REPLICA_TOKEN=' "$CONF/secrets.env" ||
    printf 'REPLICA_TOKEN=%s\n' "$(openssl rand -hex 24)" >>"$CONF/secrets.env"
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
  # What an approved client node receives: the shared Wi-Fi passphrase and
  # radio channel key, never the administrator password (ftx_setup.py).
  install -m 0640 -g ftx-setup /dev/null "$CONF/join-secrets.env"
  grep -E '^(WIFI_PSK|MESHTASTIC_PSK|MESH_SAE|REPLICA_TOKEN)=' "$CONF/secrets.env" >"$CONF/join-secrets.env" || true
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

# --- maps and Martin ---------------------------------------------------------
say "Martin $MARTIN_VERSION and maps"
install -d "$PREFIX/bin" "$STATE/maps" "$STATE/www"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if ! "$PREFIX/bin/martin" --version 2>/dev/null | grep -q "$MARTIN_VERSION"; then
  curl -fsSL -o "$tmp/martin.tgz" \
    "https://github.com/maplibre/martin/releases/download/martin-v$MARTIN_VERSION/martin-$ARCH-unknown-linux-gnu.tar.gz"
  echo "$MARTIN_SHA256  $tmp/martin.tgz" | sha256sum -c -
  tar -xzf "$tmp/martin.tgz" -C "$tmp" martin
  install -m 0755 "$tmp/martin" "$PREFIX/bin/martin"
fi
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
    "$PREFIX/ots-venv/bin/pip" install -q --upgrade pip
    "$PREFIX/ots-venv/bin/pip" install -q "opentakserver==$OTS_VERSION"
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
  [ "$LAB" -eq 1 ] || systemctl enable --now postgresql
  dbpass=$(sed -n 's|^SQLALCHEMY_DATABASE_URI=.*ots:\([^@]*\)@.*|\1|p' "$CONF/ots.env")
  if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='ots'" | grep -q 1; then
    runuser -u postgres -- psql -q -c "CREATE ROLE ots LOGIN PASSWORD '$dbpass';"
  fi
  if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='ots'" | grep -q 1; then
    runuser -u postgres -- psql -q -c "CREATE DATABASE ots OWNER ots;"
  fi
  runuser -u postgres -- psql -q -d ots -c "CREATE EXTENSION IF NOT EXISTS postgis;"

  # RabbitMQ is OpenTAKServer's internal bus; nothing on the Wi-Fi may reach it.
  # rabbitmq-env.conf(5): NODE_IP_ADDRESS binds AMQP and ERL_EPMD_ADDRESS the
  # port mapper; the Erlang kernel's inet_dist_use_interface binds the
  # distribution port (25672). All three default to every interface.
  for kv in NODE_IP_ADDRESS=127.0.0.1 ERL_EPMD_ADDRESS=127.0.0.1 \
    'SERVER_ADDITIONAL_ERL_ARGS="-kernel inet_dist_use_interface {127,0,0,1}"'; do
    grep -qx "$kv" /etc/rabbitmq/rabbitmq-env.conf 2>/dev/null ||
      printf '%s\n' "$kv" >>/etc/rabbitmq/rabbitmq-env.conf
  done
  if [ "$LAB" -eq 1 ]; then
    pgrep -x beam.smp >/dev/null || (runuser -u rabbitmq -- rabbitmq-server -detached && sleep 8)
  else
    systemctl enable rabbitmq-server
    systemctl restart rabbitmq-server
  fi

  # The installer's own steps, from site-packages/opentakserver as upstream's
  # debian_installer.sh runs them, as the ots user with the generated secrets.
  site=$("$PREFIX/ots-venv/bin/python" -c 'import opentakserver,os; print(os.path.dirname(opentakserver.__file__))')
  ots_flask() {
    # The secrets reach flask through the environment file the units use, read
    # by the ots user itself, so they never appear on a command line.
    (cd "$site" && runuser -u ots -- sh -c \
      'set -a; . /etc/fml-ftx/ots.env; set +a; exec "$0" "$@"' \
      "$PREFIX/ots-venv/bin/flask" "$@")
  }
  ots_flask ots generate-config
  python3 "$HERE/ots_config.py" "$OTS_HOME/config.yml"
  ots_flask db upgrade
  ots_flask ots create-ca
  if [ "$ROLE" = authority ]; then
    # The host's CA certificate (public), for approved nodes to check the host
    # with when they fetch its standby copy (backlog B-26).
    printf 'HOST_CA_PEM_B64=%s\n' "$(base64 -w0 "$OTS_HOME/ca/ca.pem")" >>"$CONF/join-secrets.env"
  fi

  say "OpenTAKServer UI $OTS_UI_VERSION"
  if [ -n "$BROWSER_UI" ]; then
    # A reviewed build artifact from the pinned UI source, supplied locally.
    # Keep it in place on subsequent configure/recovery; never build on a node.
    echo "$BROWSER_UI_SHA256  $BROWSER_UI" | sha256sum -c -
    stage=$(mktemp -d /var/www/html/.ftx-ui.XXXXXX)
    unzip -q "$BROWSER_UI" -d "$stage"
    [ -f "$stage/index.html" ] && [ -f "$stage/.fml-local-maps" ] || die "not an FTX browser UI archive"
    [ "$(cat "$stage/.fml-local-maps")" = "e2a9976b0494acadc777a2f94923c84348ff48a1" ] || die "browser UI source revision mismatch"
    printf '%s\n' "$OTS_UI_VERSION" >"$stage/.fml-ui-version"
    chmod 0755 "$stage"
    rm -rf /var/www/html/opentakserver
    mv "$stage" /var/www/html/opentakserver
  elif [ "$(cat /var/www/html/opentakserver/.fml-ui-version 2>/dev/null)" != "$OTS_UI_VERSION" ]; then
    [ "$OFFLINE" -eq 0 ] || die "UI not staged; provision before offline configure"
    curl -fsSL -o "$tmp/ui.zip" \
      "https://github.com/brian7704/OpenTAKServer-UI/releases/download/v$OTS_UI_VERSION/OpenTAKServer-UI-v$OTS_UI_VERSION.zip"
    echo "$OTS_UI_SHA256  $tmp/ui.zip" | sha256sum -c -
    rm -rf /var/www/html/opentakserver
    unzip -q "$tmp/ui.zip" -d /var/www/html/
    printf '%s\n' "$OTS_UI_VERSION" >/var/www/html/opentakserver/.fml-ui-version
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
    ots_flask ots issue-certificate "$gwname" >/dev/null 2>&1 || true
    for f in "$gwname.pem" "$gwname.nopass.key"; do
      [ -s "$OTS_HOME/ca/certs/$gwname/$f" ] || die "gateway certificate $f was not issued"
    done
  fi
fi

# --- LoRa gateway ------------------------------------------------------------
if [ -n "$LORA" ] || [ "$STANDARD" -eq 1 ]; then
  say "LoRa gateway"
  id ftx-gw >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin \
    --groups dialout ftx-gw
  if [ "$OFFLINE" -eq 0 ]; then
    python3 -m venv "$PREFIX/gw-venv"
    # The same version-pinned lock the LoRa bench installs (tools/install-deps.sh).
    "$PREFIX/gw-venv/bin/pip" install -q -r "$REPO/tools/requirements-lora.txt"
    "$PREFIX/gw-venv/bin/pip" install -q "pytak==$PYTAK_VERSION"
  fi
  install -d -m 0750 -o root -g ftx-gw "$CONF/gw"
  if [ "$ROLE" = authority ]; then
    # Radios refused from the setup wizard, and the gateway's list of TAK users
    # heard on LoRa that the wizard shows (backlog B-18).
    [ -e "$CONF/refused-radios.txt" ] || install -m 0644 /dev/null "$CONF/refused-radios.txt"
    install -d -m 0755 -o ftx-gw -g ftx-gw /var/lib/fml-ftx/gw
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
fi
install -m 0755 "$HERE/ftx_status.py" "$PREFIX/ftx_status.py"
install -m 0755 "$HERE/ftx_heal.py" "$PREFIX/ftx_heal.py"
git -C "$REPO" rev-parse HEAD >"$PREFIX/repo/COMMIT" 2>/dev/null || echo unknown >"$PREFIX/repo/COMMIT"

# --- render and apply ---------------------------------------------------------
say "render configuration"
render=$(mktemp -d)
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
(cd "$render" && find . -type f -print) | while IFS= read -r f; do
  mode=0644
  case "$f" in ./etc/hostapd/ftx.conf | ./etc/wpa_supplicant/*) mode=0600 ;; esac
  install -D -m "$mode" "$render/$f" "/${f#./}"
done
rm -rf "$render"
# maps/manifest.json: what access nodes copy from the host.
python3 "$HERE/ftx_setup.py" manifest --tools "$REPO/tools"
# Earlier builds of this track installed OpenTAKServer's plain-TCP CoT handler
# (port 8088, no authentication). Remove it from a node installed by one.
if [ -f /etc/systemd/system/eud_handler.service ] &&
  grep -q 'ftx_render.py' /etc/systemd/system/eud_handler.service; then
  [ "$LAB" -eq 1 ] || systemctl disable --now eud_handler.service || true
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
fi

if [ "$LAB" -eq 1 ]; then
  say "lab install complete: nothing enabled at boot, host network untouched"
  printf 'Start the services with test/ftx-2027-iec/lab-up.sh\n'
  exit 0
fi

say "network and services"
[ "$OFFLINE" -eq 1 ] ||
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q hostapd dnsmasq rfkill iw chrony \
    wpasupplicant batctl
# Keep NetworkManager (Raspberry Pi OS default) off the interfaces networkd owns.
if [ -d /etc/NetworkManager/conf.d ]; then
  cat >/etc/NetworkManager/conf.d/ftx-unmanaged.conf <<EOF
[keyfile]
unmanaged-devices=interface-name:br0;interface-name:$(python3 -c 'import sys,yaml; d=yaml.safe_load(open(sys.argv[1])); print(d.get("ap_interface","wlan0")+";interface-name:"+d.get("uplink_interface","eth0"))' "$NODE")
EOF
  systemctl reload NetworkManager || true
fi
systemctl disable --now hostapd.service 2>/dev/null || true
systemctl enable systemd-networkd
# The hardware watchdog drop-in (system.conf.d/50-ftx-watchdog.conf) is read
# by the manager itself, not by daemon-reload; it is certain from the next boot,
# and daemon-reexec ("Reexecute the systemd manager", systemctl(1)) is asked to
# pick it up now. Owner test O-21 reads the value back.
systemctl daemon-reexec
systemctl daemon-reload
units="systemd-networkd ftx-hostapd dnsmasq nginx chrony ftx-martin ftx-status.timer ftx-maps-apply.path"
if [ "$ROLE" = authority ]; then
  units="$units opentakserver cot_parser eud_handler_ssl ftx-ots-bootstrap ftx-setup ftx-heal.timer ftx-replica-export.timer ftx-failover.timer"
else
  units="$units ftx-map-sync.timer"
  # The standby node keeps a copy of the host (ftx_render.STANDBY_INDEX, B-26).
  if [ -f /etc/systemd/system/ftx-replica-pull.timer ]; then
    units="$units ftx-replica-pull.timer ftx-failover.timer"
  fi
fi
if [ "$ROLE" = authority ]; then
  # A standby that took over as host stops fetching a copy of itself.
  systemctl disable ftx-replica-pull.timer 2>/dev/null || true
fi
[ -n "$LORA" ] && units="$units ftx-lora-gw"
# Each radio mesh link's association, by the distribution's own template unit
# (os/config/systemd-units.template); networkd adds the link to bat0 once it
# has joined (B-13).
for m in $(python3 -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1])).get("mesh_links", [])))' "$CONF/node.json"); do
  units="$units wpa_supplicant@$m"
done
if [ "$ROLE" != authority ]; then
  # A node that ran as host before (setup mode, or a changed role) stops the
  # TAK server and the wizard: only the host runs them.
  for u in opentakserver cot_parser eud_handler_ssl ftx-ots-bootstrap ftx-setup ftx-heal.timer ftx-replica-export.timer; do
    systemctl disable "$u" 2>/dev/null || true
  done
fi
# Word splitting is intended: systemctl takes a unit list.
# shellcheck disable=SC2086
systemctl enable $units
if [ "$STANDARD" -eq 1 ]; then
  say "installed in setup mode"
  printf 'After a reboot, join the Wi-Fi below and open https://ots.ftx.lan/setup/\n'
  sed -n 's/^SETUP_/  /p' "$CONF/setup-wifi.txt"
fi
if [ "$OFFLINE" -eq 1 ]; then
  # The setup wizard started this, or ftx_teardown.py with --standard: restart
  # into the chosen role or into setup mode.
  say "configured as $ROLE; restarting"
  systemctl reboot
  exit 0
fi
say "installed; reboot to bring the access point up"
 || die "browser UI SHA-256 required"
  BROWSER_UI=$(realpath "$BROWSER_UI")
fi
if [ "$STANDARD" -eq 1 ]; then
  # Setup mode: a placeholder deployment the wizard replaces. Its node is a
  # host on its own, with the uplink port left out of the bridge so that two
  # nodes in setup mode never meet each other's DHCP.
  install -d -m 0755 "$CONF"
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
  aarch64) MARTIN_SHA256=$MARTIN_SHA256_AARCH64 ;;
  x86_64) MARTIN_SHA256=$MARTIN_SHA256_X86_64 ;;
esac

if [ "$OFFLINE" -eq 0 ]; then
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3 python3-yaml \
    python3-venv python3-qrcode curl ca-certificates openssl unzip nginx
fi

# The renderer refuses before anything is installed if the inputs are wrong.
python3 "$HERE/ftx_render.py" check --deployment "$DEPLOYMENT" --node "$NODE"
ROLE=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["role"])' "$NODE")
LORA=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1])).get("lora_device") or "")' "$NODE")
# --standard installs the software of both roles on every node; the role the
# wizard picks later decides which of it runs.
SOFT_ROLE=$ROLE
[ "$STANDARD" -eq 1 ] && SOFT_ROLE=authority
[ "$OFFLINE" -eq 1 ] && [ ! -x "$PREFIX/bin/martin" ] && die "--configure needs --standard first"

# --- secrets -----------------------------------------------------------------
# Generated on the node, mode 0600, never in the repository. secrets.env holds
# only the Wi-Fi passphrase and is the one file copied to access nodes; the
# administrator password (ots-admin.env) and OpenTAKServer's own secrets
# (ots.env) never leave the authority.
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
  printf 'MESH_SAE=%s\n' "$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 16)" \
    >>"$CONF/secrets.env"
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
  fi
  sed -i '/^OTS_ADMIN_PASSWORD=/d' "$CONF/secrets.env"
  chmod 0600 "$CONF/ots-admin.env"
  # The token the standby presents to fetch this host's copy (ftx_replica.py,
  # backlog B-26). Shared with approved nodes through join-secrets.env.
  grep -q '^REPLICA_TOKEN=' "$CONF/secrets.env" ||
    printf 'REPLICA_TOKEN=%s\n' "$(openssl rand -hex 24)" >>"$CONF/secrets.env"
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
  # What an approved client node receives: the shared Wi-Fi passphrase and
  # radio channel key, never the administrator password (ftx_setup.py).
  install -m 0640 -g ftx-setup /dev/null "$CONF/join-secrets.env"
  grep -E '^(WIFI_PSK|MESHTASTIC_PSK|MESH_SAE|REPLICA_TOKEN)=' "$CONF/secrets.env" >"$CONF/join-secrets.env" || true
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

# --- maps and Martin ---------------------------------------------------------
say "Martin $MARTIN_VERSION and maps"
install -d "$PREFIX/bin" "$STATE/maps" "$STATE/www"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if ! "$PREFIX/bin/martin" --version 2>/dev/null | grep -q "$MARTIN_VERSION"; then
  curl -fsSL -o "$tmp/martin.tgz" \
    "https://github.com/maplibre/martin/releases/download/martin-v$MARTIN_VERSION/martin-$ARCH-unknown-linux-gnu.tar.gz"
  echo "$MARTIN_SHA256  $tmp/martin.tgz" | sha256sum -c -
  tar -xzf "$tmp/martin.tgz" -C "$tmp" martin
  install -m 0755 "$tmp/martin" "$PREFIX/bin/martin"
fi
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
    "$PREFIX/ots-venv/bin/pip" install -q --upgrade pip
    "$PREFIX/ots-venv/bin/pip" install -q "opentakserver==$OTS_VERSION"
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
  [ "$LAB" -eq 1 ] || systemctl enable --now postgresql
  dbpass=$(sed -n 's|^SQLALCHEMY_DATABASE_URI=.*ots:\([^@]*\)@.*|\1|p' "$CONF/ots.env")
  if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='ots'" | grep -q 1; then
    runuser -u postgres -- psql -q -c "CREATE ROLE ots LOGIN PASSWORD '$dbpass';"
  fi
  if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='ots'" | grep -q 1; then
    runuser -u postgres -- psql -q -c "CREATE DATABASE ots OWNER ots;"
  fi
  runuser -u postgres -- psql -q -d ots -c "CREATE EXTENSION IF NOT EXISTS postgis;"

  # RabbitMQ is OpenTAKServer's internal bus; nothing on the Wi-Fi may reach it.
  # rabbitmq-env.conf(5): NODE_IP_ADDRESS binds AMQP and ERL_EPMD_ADDRESS the
  # port mapper; the Erlang kernel's inet_dist_use_interface binds the
  # distribution port (25672). All three default to every interface.
  for kv in NODE_IP_ADDRESS=127.0.0.1 ERL_EPMD_ADDRESS=127.0.0.1 \
    'SERVER_ADDITIONAL_ERL_ARGS="-kernel inet_dist_use_interface {127,0,0,1}"'; do
    grep -qx "$kv" /etc/rabbitmq/rabbitmq-env.conf 2>/dev/null ||
      printf '%s\n' "$kv" >>/etc/rabbitmq/rabbitmq-env.conf
  done
  if [ "$LAB" -eq 1 ]; then
    pgrep -x beam.smp >/dev/null || (runuser -u rabbitmq -- rabbitmq-server -detached && sleep 8)
  else
    systemctl enable rabbitmq-server
    systemctl restart rabbitmq-server
  fi

  # The installer's own steps, from site-packages/opentakserver as upstream's
  # debian_installer.sh runs them, as the ots user with the generated secrets.
  site=$("$PREFIX/ots-venv/bin/python" -c 'import opentakserver,os; print(os.path.dirname(opentakserver.__file__))')
  ots_flask() {
    # The secrets reach flask through the environment file the units use, read
    # by the ots user itself, so they never appear on a command line.
    (cd "$site" && runuser -u ots -- sh -c \
      'set -a; . /etc/fml-ftx/ots.env; set +a; exec "$0" "$@"' \
      "$PREFIX/ots-venv/bin/flask" "$@")
  }
  ots_flask ots generate-config
  python3 "$HERE/ots_config.py" "$OTS_HOME/config.yml"
  ots_flask db upgrade
  ots_flask ots create-ca
  if [ "$ROLE" = authority ]; then
    # The host's CA certificate (public), for approved nodes to check the host
    # with when they fetch its standby copy (backlog B-26).
    printf 'HOST_CA_PEM_B64=%s\n' "$(base64 -w0 "$OTS_HOME/ca/ca.pem")" >>"$CONF/join-secrets.env"
  fi

  say "OpenTAKServer UI $OTS_UI_VERSION"
  if [ "$(cat /var/www/html/opentakserver/.fml-ui-version 2>/dev/null)" != "$OTS_UI_VERSION" ]; then
    curl -fsSL -o "$tmp/ui.zip" \
      "https://github.com/brian7704/OpenTAKServer-UI/releases/download/v$OTS_UI_VERSION/OpenTAKServer-UI-v$OTS_UI_VERSION.zip"
    echo "$OTS_UI_SHA256  $tmp/ui.zip" | sha256sum -c -
    rm -rf /var/www/html/opentakserver
    unzip -q "$tmp/ui.zip" -d /var/www/html/
    printf '%s\n' "$OTS_UI_VERSION" >/var/www/html/opentakserver/.fml-ui-version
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
    ots_flask ots issue-certificate "$gwname" >/dev/null 2>&1 || true
    for f in "$gwname.pem" "$gwname.nopass.key"; do
      [ -s "$OTS_HOME/ca/certs/$gwname/$f" ] || die "gateway certificate $f was not issued"
    done
  fi
fi

# --- LoRa gateway ------------------------------------------------------------
if [ -n "$LORA" ] || [ "$STANDARD" -eq 1 ]; then
  say "LoRa gateway"
  id ftx-gw >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin \
    --groups dialout ftx-gw
  if [ "$OFFLINE" -eq 0 ]; then
    python3 -m venv "$PREFIX/gw-venv"
    # The same version-pinned lock the LoRa bench installs (tools/install-deps.sh).
    "$PREFIX/gw-venv/bin/pip" install -q -r "$REPO/tools/requirements-lora.txt"
    "$PREFIX/gw-venv/bin/pip" install -q "pytak==$PYTAK_VERSION"
  fi
  install -d -m 0750 -o root -g ftx-gw "$CONF/gw"
  if [ "$ROLE" = authority ]; then
    # Radios refused from the setup wizard, and the gateway's list of TAK users
    # heard on LoRa that the wizard shows (backlog B-18).
    [ -e "$CONF/refused-radios.txt" ] || install -m 0644 /dev/null "$CONF/refused-radios.txt"
    install -d -m 0755 -o ftx-gw -g ftx-gw /var/lib/fml-ftx/gw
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
fi
install -m 0755 "$HERE/ftx_status.py" "$PREFIX/ftx_status.py"
install -m 0755 "$HERE/ftx_heal.py" "$PREFIX/ftx_heal.py"
git -C "$REPO" rev-parse HEAD >"$PREFIX/repo/COMMIT" 2>/dev/null || echo unknown >"$PREFIX/repo/COMMIT"

# --- render and apply ---------------------------------------------------------
say "render configuration"
render=$(mktemp -d)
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
(cd "$render" && find . -type f -print) | while IFS= read -r f; do
  mode=0644
  case "$f" in ./etc/hostapd/ftx.conf | ./etc/wpa_supplicant/*) mode=0600 ;; esac
  install -D -m "$mode" "$render/$f" "/${f#./}"
done
rm -rf "$render"
# maps/manifest.json: what access nodes copy from the host.
python3 "$HERE/ftx_setup.py" manifest --tools "$REPO/tools"
# Earlier builds of this track installed OpenTAKServer's plain-TCP CoT handler
# (port 8088, no authentication). Remove it from a node installed by one.
if [ -f /etc/systemd/system/eud_handler.service ] &&
  grep -q 'ftx_render.py' /etc/systemd/system/eud_handler.service; then
  [ "$LAB" -eq 1 ] || systemctl disable --now eud_handler.service || true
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
fi

if [ "$LAB" -eq 1 ]; then
  say "lab install complete: nothing enabled at boot, host network untouched"
  printf 'Start the services with test/ftx-2027-iec/lab-up.sh\n'
  exit 0
fi

say "network and services"
[ "$OFFLINE" -eq 1 ] ||
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q hostapd dnsmasq rfkill iw chrony \
    wpasupplicant batctl
# Keep NetworkManager (Raspberry Pi OS default) off the interfaces networkd owns.
if [ -d /etc/NetworkManager/conf.d ]; then
  cat >/etc/NetworkManager/conf.d/ftx-unmanaged.conf <<EOF
[keyfile]
unmanaged-devices=interface-name:br0;interface-name:$(python3 -c 'import sys,yaml; d=yaml.safe_load(open(sys.argv[1])); print(d.get("ap_interface","wlan0")+";interface-name:"+d.get("uplink_interface","eth0"))' "$NODE")
EOF
  systemctl reload NetworkManager || true
fi
systemctl disable --now hostapd.service 2>/dev/null || true
systemctl enable systemd-networkd
# The hardware watchdog drop-in (system.conf.d/50-ftx-watchdog.conf) is read
# by the manager itself, not by daemon-reload; it is certain from the next boot,
# and daemon-reexec ("Reexecute the systemd manager", systemctl(1)) is asked to
# pick it up now. Owner test O-21 reads the value back.
systemctl daemon-reexec
systemctl daemon-reload
units="systemd-networkd ftx-hostapd dnsmasq nginx chrony ftx-martin ftx-status.timer ftx-maps-apply.path"
if [ "$ROLE" = authority ]; then
  units="$units opentakserver cot_parser eud_handler_ssl ftx-ots-bootstrap ftx-setup ftx-heal.timer ftx-replica-export.timer ftx-failover.timer"
else
  units="$units ftx-map-sync.timer"
  # The standby node keeps a copy of the host (ftx_render.STANDBY_INDEX, B-26).
  if [ -f /etc/systemd/system/ftx-replica-pull.timer ]; then
    units="$units ftx-replica-pull.timer ftx-failover.timer"
  fi
fi
if [ "$ROLE" = authority ]; then
  # A standby that took over as host stops fetching a copy of itself.
  systemctl disable ftx-replica-pull.timer 2>/dev/null || true
fi
[ -n "$LORA" ] && units="$units ftx-lora-gw"
# Each radio mesh link's association, by the distribution's own template unit
# (os/config/systemd-units.template); networkd adds the link to bat0 once it
# has joined (B-13).
for m in $(python3 -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1])).get("mesh_links", [])))' "$CONF/node.json"); do
  units="$units wpa_supplicant@$m"
done
if [ "$ROLE" != authority ]; then
  # A node that ran as host before (setup mode, or a changed role) stops the
  # TAK server and the wizard: only the host runs them.
  for u in opentakserver cot_parser eud_handler_ssl ftx-ots-bootstrap ftx-setup ftx-heal.timer ftx-replica-export.timer; do
    systemctl disable "$u" 2>/dev/null || true
  done
fi
# Word splitting is intended: systemctl takes a unit list.
# shellcheck disable=SC2086
systemctl enable $units
if [ "$STANDARD" -eq 1 ]; then
  say "installed in setup mode"
  printf 'After a reboot, join the Wi-Fi below and open https://ots.ftx.lan/setup/\n'
  sed -n 's/^SETUP_/  /p' "$CONF/setup-wifi.txt"
fi
if [ "$OFFLINE" -eq 1 ]; then
  # The setup wizard started this, or ftx_teardown.py with --standard: restart
  # into the chosen role or into setup mode.
  say "configured as $ROLE; restarting"
  systemctl reboot
  exit 0
fi
say "installed; reboot to bring the access point up"
