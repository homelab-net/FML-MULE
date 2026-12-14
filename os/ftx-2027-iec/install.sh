#!/bin/bash
# Install one FTX 2027 experimental node on a standard Linux distribution.
#
# Usage:
#   sudo os/ftx-2027-iec/install.sh --deployment FILE --node FILE
#        [--secrets FILE] [--maps DIR] [--lab]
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

DEPLOYMENT='' NODE='' SECRETS='' MAPS='' LAB=0
while [ $# -gt 0 ]; do
  case "$1" in
    --deployment) DEPLOYMENT=$2 && shift 2 ;;
    --node) NODE=$2 && shift 2 ;;
    --secrets) SECRETS=$2 && shift 2 ;;
    --maps) MAPS=$2 && shift 2 ;;
    --lab) LAB=1 && shift ;;
    *) die "unknown argument $1 (see the usage comment at the top)" ;;
  esac
done
if [ -z "$DEPLOYMENT" ] || [ -z "$NODE" ]; then
  die "--deployment and --node are required"
fi
[ "$(id -u)" -eq 0 ] || die "run as root"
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

apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3 python3-yaml \
  python3-venv curl ca-certificates openssl unzip nginx

# The renderer refuses before anything is installed if the inputs are wrong.
python3 "$HERE/ftx_render.py" check --deployment "$DEPLOYMENT" --node "$NODE"
ROLE=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["role"])' "$NODE")
LORA=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1])).get("lora_device") or "")' "$NODE")

# --- secrets -----------------------------------------------------------------
# Generated on the node, mode 0600, never in the repository. secrets.env holds
# only the Wi-Fi passphrase and is the one file copied to access nodes; the
# administrator password (ots-admin.env) and OpenTAKServer's own secrets
# (ots.env) never leave the authority.
say "secrets"
install -d -m 0755 "$CONF"
if [ -n "$SECRETS" ]; then
  install -m 0600 "$SECRETS" "$CONF/secrets.env"
elif [ ! -f "$CONF/secrets.env" ]; then
  [ "$ROLE" = authority ] || die "an access node needs --secrets from the authority"
  umask 077
  printf 'WIFI_PSK=%s\n' "$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 20)" \
    >"$CONF/secrets.env"
  umask 022
fi
chmod 0600 "$CONF/secrets.env"
if [ "$ROLE" = authority ]; then
  if [ ! -f "$CONF/ots-admin.env" ]; then
    umask 077
    # An install from before 2026-12-13 kept this line in secrets.env; move it.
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
fi
# The node keeps its own copies, which the wizard's map installs rewrite. After
# the first install the wizard owns the map list, so a reinstall keeps it.
python3 - "$DEPLOYMENT" "$CONF/deployment.yml" <<'PYEOF'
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
install -m 0644 "$NODE" "$CONF/node.yml"
chmod 0644 "$CONF/deployment.yml"

# --- maps and Martin ---------------------------------------------------------
say "Martin $MARTIN_VERSION and maps"
install -d "$PREFIX/bin" "$STATE/maps" "$STATE/www"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL -o "$tmp/martin.tgz" \
  "https://github.com/maplibre/martin/releases/download/martin-v$MARTIN_VERSION/martin-$ARCH-unknown-linux-gnu.tar.gz"
echo "$MARTIN_SHA256  $tmp/martin.tgz" | sha256sum -c -
tar -xzf "$tmp/martin.tgz" -C "$tmp" martin
install -m 0755 "$tmp/martin" "$PREFIX/bin/martin"
if [ -n "$MAPS" ]; then
  for f in "$MAPS"/*.mbtiles; do
    [ -e "$f" ] || continue
    python3 "$REPO/tools/ftx-mbtiles.py" validate "$f"
    install -m 0644 "$f" "$STATE/maps/"
  done
fi

# --- OpenTAKServer (authority only) -----------------------------------------
if [ "$ROLE" = authority ]; then
  say "OpenTAKServer $OTS_VERSION"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q postgresql postgis \
    rabbitmq-server python3-dev gcc libnginx-mod-stream
  PG=$(pg_config --version | grep -oE '[0-9]+' | head -1)
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q "postgresql-$PG-postgis-3"
  id ots >/dev/null 2>&1 || useradd --system --home-dir "$OTS_HOME" --create-home \
    --shell /usr/sbin/nologin ots
  python3 -m venv "$PREFIX/ots-venv"
  "$PREFIX/ots-venv/bin/pip" install -q --upgrade pip
  "$PREFIX/ots-venv/bin/pip" install -q "opentakserver==$OTS_VERSION"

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

  say "OpenTAKServer UI $OTS_UI_VERSION"
  curl -fsSL -o "$tmp/ui.zip" \
    "https://github.com/brian7704/OpenTAKServer-UI/releases/download/v$OTS_UI_VERSION/OpenTAKServer-UI-v$OTS_UI_VERSION.zip"
  echo "$OTS_UI_SHA256  $tmp/ui.zip" | sha256sum -c -
  rm -rf /var/www/html/opentakserver
  unzip -q "$tmp/ui.zip" -d /var/www/html/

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
if [ -n "$LORA" ]; then
  say "LoRa gateway"
  id ftx-gw >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin \
    --groups dialout ftx-gw
  python3 -m venv "$PREFIX/gw-venv"
  # The same version-pinned lock the LoRa bench installs (tools/install-deps.sh).
  "$PREFIX/gw-venv/bin/pip" install -q -r "$REPO/tools/requirements-lora.txt"
  "$PREFIX/gw-venv/bin/pip" install -q "pytak==$PYTAK_VERSION"
  install -d -m 0750 -o root -g ftx-gw "$CONF/gw"
  if [ "$ROLE" = authority ]; then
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
for d in mule os/ftx-2027-iec test/bench tools; do
  install -d "$PREFIX/repo/$d"
  cp -a "$REPO/$d/." "$PREFIX/repo/$d/"
done
install -m 0755 "$HERE/ftx_status.py" "$PREFIX/ftx_status.py"
git -C "$REPO" rev-parse HEAD >"$PREFIX/repo/COMMIT" 2>/dev/null || echo unknown >"$PREFIX/repo/COMMIT"

# --- render and apply ---------------------------------------------------------
say "render configuration"
render=$(mktemp -d)
python3 "$HERE/ftx_render.py" render --deployment "$CONF/deployment.yml" --node "$CONF/node.yml" \
  --secrets "$CONF/secrets.env" --out "$render" --maps-dir "$STATE/maps" >/dev/null
# File by file, with explicit modes. Never copy the render root itself: it is a
# mktemp directory (mode 0700), and copying it onto / with its metadata made /
# unreadable to every non-root user in the first laboratory run (2026-12-13).
(cd "$render" && find . -type f -print) | while IFS= read -r f; do
  mode=0644
  case "$f" in ./etc/hostapd/ftx.conf) mode=0600 ;; esac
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
fi

if [ "$LAB" -eq 1 ]; then
  say "lab install complete: nothing enabled at boot, host network untouched"
  printf 'Start the services with test/ftx-2027-iec/lab-up.sh\n'
  exit 0
fi

say "network and services"
DEBIAN_FRONTEND=noninteractive apt-get install -y -q hostapd dnsmasq rfkill iw chrony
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
systemctl daemon-reload
units="systemd-networkd ftx-hostapd dnsmasq nginx chrony ftx-martin ftx-status.timer ftx-maps-apply.path"
if [ "$ROLE" = authority ]; then
  units="$units opentakserver cot_parser eud_handler_ssl ftx-ots-bootstrap ftx-setup"
else
  units="$units ftx-map-sync.timer"
fi
[ -n "$LORA" ] && units="$units ftx-lora-gw"
# Word splitting is intended: systemctl takes a unit list.
# shellcheck disable=SC2086
systemctl enable $units
say "installed; reboot to bring the access point up"
