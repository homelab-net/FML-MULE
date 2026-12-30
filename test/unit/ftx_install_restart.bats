#!/usr/bin/env bats
# install.sh --configure ends by restarting the node, and people wait for it on
# a takeover. It must not restart the message broker first, enable what is
# enabled, or issue the gateway a certificate it has. Stand-ins for systemctl
# and flask; real openssl with throwaway keys.

bats_require_minimum_version 1.5.0

setup() {
  repo="$BATS_TEST_DIRNAME/../.."
  OTS_HOME="$BATS_TEST_TMPDIR/ots" UNITS="$BATS_TEST_TMPDIR/units" OFFLINE=1 LAB=0
  mkdir -p "$OTS_HOME/ca/certs" "$UNITS" "$BATS_TEST_TMPDIR/bin"
  export CALLS="$BATS_TEST_TMPDIR/calls" IS="$BATS_TEST_TMPDIR/is"
  : >"$CALLS"
  # Every unit is enabled and running while the file $IS exists.
  cat >"$BATS_TEST_TMPDIR/bin/systemctl" <<'STUB'
#!/bin/sh
case "$1" in is-enabled | is-active) [ -e "$IS" ] && exit 0 || exit 1 ;; esac
echo "$*" >>"$CALLS"
STUB
  chmod +x "$BATS_TEST_TMPDIR/bin/systemctl"
  PATH="$BATS_TEST_TMPDIR/bin:$PATH"
  ots_flask() { echo "flask $*" >>"$CALLS"; }
  eval "$(sed -n '/^ots_bus() {$/,/^}$/p; /^ots_queue_limit() {$/,/^}$/p; /^ots_database_up() {$/,/^}$/p; /^gateway_cert_good() {$/,/^}$/p; /^gateway_cert() {$/,/^}$/p; /^standby_gateway() {$/,/^}$/p; /^keep_line() {$/,/^}$/p; /^swap_in() {$/,/^}$/p; /^publish_rendered() {$/,/^}$/p; /^bus_down_early() {$/,/^}$/p; /^no_cloud_init() {$/,/^}$/p; /^ots_patch() {$/,/^}$/p; /^units_on() {$/,/^}$/p; /^units_off() {$/,/^}$/p; /^drop_standby() {/,/^}$/p' \
    "$repo/os/ftx-2027-iec/install.sh")"
}

calls() { tr '\n' ',' <"$CALLS"; }

# ca NAME ; cert CA NAME DAYS: a throwaway authority, and a certificate by it.
ca() {
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=$1" \
    -keyout "$BATS_TEST_TMPDIR/$1.key" -out "$BATS_TEST_TMPDIR/$1.pem" 2>/dev/null
}
cert() {
  d="$OTS_HOME/ca/certs/$2" && mkdir -p "$d"
  openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$2" \
    -keyout "$d/$2.nopass.key" -out "$BATS_TEST_TMPDIR/csr" 2>/dev/null
  openssl x509 -req -in "$BATS_TEST_TMPDIR/csr" -CA "$BATS_TEST_TMPDIR/$1.pem" \
    -CAkey "$BATS_TEST_TMPDIR/$1.key" -days "$3" -out "$d/$2.pem" 2>/dev/null
}

@test "a reconfigure of a node that is set up leaves the broker alone" {
  touch "$IS"
  ots_bus
  : >"$CALLS"
  ots_bus
  [ "$(calls)" = "" ]
}

@test "a reconfigure enables a broker that is not, and does not start it" {
  ots_bus
  [ "$(calls)" = "daemon-reload,enable rabbitmq-server," ]
}

@test "a first install starts the broker with its loopback settings" {
  OFFLINE=0
  ots_bus
  grep -qx 'ListenStream=127.0.0.1:4369' "$UNITS/epmd.socket.d/ftx-loopback.conf"
  [ "$(calls)" = "daemon-reload,enable rabbitmq-server,stop rabbitmq-server epmd.service epmd.socket,start epmd.socket rabbitmq-server," ]
}

@test "a node that changes role stops the broker while it writes the rest (BB-94)" {
  CONF="$BATS_TEST_TMPDIR/conf" && mkdir "$CONF"
  bus_down_early
  [ -z "$(calls)" ]
  : >"$CONF/role.pending"
  OFFLINE=0
  bus_down_early
  [ -z "$(calls)" ]
  OFFLINE=1
  bus_down_early
  [ "$(calls)" = "stop --no-block rabbitmq-server," ]
}

@test "cloud-init runs at no later start, and is not needed (BB-94)" {
  CLOUD="$BATS_TEST_TMPDIR/cloud"
  no_cloud_init
  [ ! -e "$CLOUD" ]
  mkdir "$CLOUD"
  no_cloud_init
  [ -e "$CLOUD/cloud-init.disabled" ]
}

@test "OpenTAKServer is looked up, not loaded, to find its folder (BB-94)" {
  run ! grep -q "import opentakserver" "$repo/os/ftx-2027-iec/install.sh"
}

@test "OpenTAKServer is patched again only when a file changed (BB-94)" {
  PREFIX="$BATS_TEST_TMPDIR/p" HERE="$BATS_TEST_TMPDIR/h" site="$BATS_TEST_TMPDIR/s"
  mkdir -p "$PREFIX/ots-venv/bin" "$HERE" "$site"
  echo a >"$site/a.py"
  echo p >"$HERE/patch-ots-position.py"
  echo f >"$HERE/patch-ots-files.py"
  echo v >"$HERE/patch-ots-video.py"
  all="patch-ots-position.py,patch-ots-files.py,patch-ots-video.py,"
  printf '#!/bin/sh\nbasename "$1" >>"%s"\nexit "${PATCH_RC:-0}"\n' "$CALLS" >"$PREFIX/ots-venv/bin/python"
  chmod +x "$PREFIX/ots-venv/bin/python"
  ots_patch
  ots_patch
  [ "$(calls)" = "$all" ]
  echo b >"$site/a.py"
  ots_patch
  echo q >"$HERE/patch-ots-position.py"
  ots_patch
  echo g >"$HERE/patch-ots-files.py"
  ots_patch
  echo q >"$HERE/patch-ots-video.py"
  ots_patch
  ots_patch
  [ "$(calls)" = "$all$all$all$all$all" ]
  rm "$site/a.py"
  export PATCH_RC=1
  run bash -c "$(declare -f ots_patch); set -e; PREFIX='$PREFIX' HERE='$HERE' site='$site'; ots_patch"
  [ "$status" -ne 0 ]
  [ ! -e "$PREFIX/ots-patched.sha256" ] # so the next run patches
}

@test "the database is enabled and started only when it is not" {
  ots_database_up
  touch "$IS"
  ots_database_up
  [ "$(calls)" = "enable --now postgresql," ]
}

@test "a gateway certificate is kept only if this CA made it, it lasts, and its key fits" {
  ca exercise && ca other
  cp "$BATS_TEST_TMPDIR/exercise.pem" "$OTS_HOME/ca/ca.pem"
  run ! gateway_cert_good gw_none
  cert exercise gw_good 20
  gateway_cert_good gw_good
  cert other gw_foreign 20
  run ! gateway_cert_good gw_foreign
  cert exercise gw_old 2
  run ! gateway_cert_good gw_old
  cert exercise gw_mixed 20
  cp "$OTS_HOME/ca/certs/gw_good/gw_good.nopass.key" "$OTS_HOME/ca/certs/gw_mixed/gw_mixed.nopass.key"
  run ! gateway_cert_good gw_mixed
  : >"$OTS_HOME/ca/certs/gw_good/gw_good.nopass.key"
  run ! gateway_cert_good gw_good
}

@test "the host makes the gateway certificate of the node that would take over (BB-92)" {
  ca exercise
  cp "$BATS_TEST_TMPDIR/exercise.pem" "$OTS_HOME/ca/ca.pem"
  HERE="$repo/os/ftx-2027-iec" CONF="$BATS_TEST_TMPDIR"
  standby_gateway
  [ "$(calls)" = "flask ots issue-certificate gw_mule_2," ]
  : >"$CALLS"
  cert exercise gw_mule_2 20
  standby_gateway
  [ "$(calls)" = "" ]
}

@test "a takeover makes no certificate for another node (BB-92)" {
  ca exercise
  cp "$BATS_TEST_TMPDIR/exercise.pem" "$OTS_HOME/ca/ca.pem"
  HERE="$repo/os/ftx-2027-iec" CONF="$BATS_TEST_TMPDIR"
  touch "$CONF/role.pending"
  standby_gateway
  [ "$(calls)" = "" ]
}

@test "enabling and disabling units never makes systemd read every unit again" {
  mkdir "$BATS_TEST_TMPDIR/init.d" && touch "$BATS_TEST_TMPDIR/init.d/chrony"
  SYSV="$BATS_TEST_TMPDIR/init.d"
  units_on chrony ftx-go
  units_off ftx-setup
  touch "$IS"
  units_on chrony ftx-go
  # chrony has an init script too, whose tool reloads whatever is asked of it:
  # once enabled, it is left alone. ftx-go may have a new [Install] section.
  [ "$(calls)" = "enable --no-reload chrony ftx-go,disable --no-reload ftx-setup,enable --no-reload ftx-go," ]
}

@test "the installer enables and disables units only without a reload" {
  run grep -nE '^ *systemctl (enable|disable) ' "$repo/os/ftx-2027-iec/install.sh"
  while IFS= read -r line; do
    case "$line" in
      *--no-reload* | *'enable --now postgresql'* | *'enable rabbitmq-server'*) ;;
      *) echo "$line" && return 1 ;;
    esac
  done <<<"$output"
}

@test "every rendered file is published in one go, the secret ones for root alone" {
  HERE="$repo/os/ftx-2027-iec" from="$BATS_TEST_TMPDIR/from" to="$BATS_TEST_TMPDIR/to"
  units=etc/systemd/network
  mkdir -p "$from/$units/br0.network.d" "$from/etc/hostapd" "$from/etc/wpa_supplicant" \
    "$from/etc/fml-ftx" "$to/$units"
  for f in $units/b.network $units/br0.network.d/x.conf etc/hostapd/ftx.conf \
    etc/wpa_supplicant/w.conf etc/fml-ftx/nodes.key; do
    echo "new $f" >"$from/$f"
  done
  echo old >"$to/$units/b.network"
  real=$(command -v python3)
  printf '#!/bin/sh\necho python >>"%s"\nexec "%s" "$@"\n' "$CALLS" "$real" \
    >"$BATS_TEST_TMPDIR/bin/python3"
  chmod +x "$BATS_TEST_TMPDIR/bin/python3"
  publish_rendered "$from" "$to"
  diff -r "$from" "$to"
  [ "$(cd "$to" && find . -type f -perm 600 | sort | tr '\n' ' ')" = \
    "./etc/fml-ftx/nodes.key ./etc/hostapd/ftx.conf ./etc/wpa_supplicant/w.conf " ]
  [ "$(cd "$to" && find . -type f -perm 644 | wc -l)" -eq 2 ]
  [ "$(calls)" = "python," ]
}

@test "a password file is replaced whole, flushed first, and only when it changes" {
  f="$BATS_TEST_TMPDIR/secrets.env"
  printf 'WIFI_PSK=example\nOTS_ADMIN_PASSWORD=example\nKEY=old\n' >"$f"
  chmod 640 "$f"
  for t in sync mv; do
    real=$(command -v $t)
    printf '#!/bin/sh\necho "%s $*" >>"%s"\nexec "%s" "$@"\n' $t "$CALLS" "$real" \
      >"$BATS_TEST_TMPDIR/bin/$t"
    chmod +x "$BATS_TEST_TMPDIR/bin/$t"
  done
  keep_line "$f" OTS_ADMIN_PASSWORD
  [ "$(calls)" = "sync $f.new,mv -f $f.new $f,sync $BATS_TEST_TMPDIR," ]
  [ "$(cat "$f")" = "$(printf 'WIFI_PSK=example\nKEY=old')" ]
  keep_line "$f" KEY a+b/c==
  [ "$(cat "$f")" = "$(printf 'WIFI_PSK=example\nKEY=a+b/c==')" ]
  [ "$(stat -c %a "$f")" = 640 ]
  # A takeover runs all of this on files that are already right.
  : >"$CALLS"
  keep_line "$f" KEY a+b/c==
  keep_line "$f" OTS_ADMIN_PASSWORD
  [ "$(calls)" = "" ]
  [ ! -e "$f.new" ]
}

@test "the installer writes its password files no other way once they exist" {
  run grep -nE '(sed -i.*|>>.*)(secrets|ots-admin)\.env' "$repo/os/ftx-2027-iec/install.sh"
  [ "$status" -eq 1 ]
}

@test "an install limits what waits for each phone, a takeover does not wait for it (B-50)" {
  HERE="$repo/os/ftx-2027-iec"
  printf '#!/bin/sh\nprintf "%%s\\n" "$@" >>"$CALLS"\n' >"$BATS_TEST_TMPDIR/bin/rabbitmqctl"
  chmod +x "$BATS_TEST_TMPDIR/bin/rabbitmqctl"
  ots_queue_limit
  [ -z "$(calls)" ]
  OFFLINE=0
  ots_queue_limit
  [ "$(sed -n 1,4p "$CALLS" | xargs)" = "set_policy --apply-to queues ftx-waiting" ]
  [ "$(sed -n 6p "$CALLS")" = '{"max-length":2000,"overflow":"drop-head"}' ]
  # Every phone's line, and none of the server's own.
  pattern=$(sed -n 5p "$CALLS")
  printf '%s\n' ANDROID-1 Example cot_parser2 | grep -cP "$pattern" | grep -qx 3
  run -1 grep -P "$pattern" <<<$'cot_parser\nfed_daemon\nmeshtastic'
}

@test "an install goes on without the limit, and says so (B-50)" {
  HERE="$repo/os/ftx-2027-iec" OFFLINE=0
  printf '#!/bin/sh\nexit 1\n' >"$BATS_TEST_TMPDIR/bin/rabbitmqctl"
  chmod +x "$BATS_TEST_TMPDIR/bin/rabbitmqctl"
  run ots_queue_limit
  [ "$status" -eq 0 ]
  [[ "$output" == *"warning: no limit"* ]]
}

@test "a node that is no longer the standby stops copying the host" {
  render="$BATS_TEST_TMPDIR/render" && mkdir -p "$render"
  touch "$UNITS/ftx-replica-pull.timer" "$UNITS/ftx-replica-pull.service"
  ROLE=authority drop_standby "$render" "$UNITS"
  [ -e "$UNITS/ftx-replica-pull.timer" ]
  touch "$render/ftx-replica-pull.timer"
  ROLE=access drop_standby "$render" "$UNITS"
  [ -e "$UNITS/ftx-replica-pull.timer" ] && [ "$(calls)" = "" ]
  rm "$render/ftx-replica-pull.timer"
  ROLE=access drop_standby "$render" "$UNITS"
  [ ! -e "$UNITS/ftx-replica-pull.timer" ] && [ ! -e "$UNITS/ftx-replica-pull.service" ]
  [ "$(calls)" = "disable --no-reload ftx-replica-pull.timer ftx-failover.timer," ]
  grep -qF 'drop_standby "$render/etc/systemd/system" /etc/systemd/system' \
    "$repo/os/ftx-2027-iec/install.sh"
}
