#!/bin/bash
# Install and smoke-test an FTX TAK host on Debian 13 arm64, the Pis' system,
# then rebuild it from the offline kit with no network.
#
# Usage, inside a disposable privileged Debian 13 arm64 container whose
# working directory is a checkout of this repository:
#   test/ftx-2027-iec/pi-arch.sh online  OUT   # kit, packages, install, smoke
#   test/ftx-2027-iec/pi-arch.sh offline OUT   # in a fresh container with no
#                                              # network: rebuild from OUT/kit
#
# Program Owner, 2026-12-18: "Pi install in emulation" before the bench. This
# runs on GitHub's arm64 runner, so it is the Pis' processor architecture and
# operating system, not a Pi: no Pi kernel, firmware, radio or Wi-Fi, and no
# systemd as PID 1 (install.sh --lab and lab-up.sh, as the x86 lab jobs).
# SIMULATED.

set -eu

MODE=${1:?usage: pi-arch.sh online|offline OUT}
OUT=${2:?usage: pi-arch.sh online|offline OUT}
FTX=os/ftx-2027-iec

[ "$(uname -m)" = aarch64 ] || {
  echo "not arm64: $(uname -m)" >&2
  exit 1
}
# shellcheck disable=SC1091
. /etc/os-release
if [ "$ID" != debian ] || [ "$VERSION_ID" != 13 ]; then
  echo "not Debian 13: $ID $VERSION_ID" >&2
  exit 1
fi

# The example deployment with a synthetic map and no radio, as the x86
# workload job writes it.
inputs() {
  python3 - "$OUT" <<'PY'
import sys
from pathlib import Path

import yaml

out = Path(sys.argv[1])
root = Path("os/ftx-2027-iec/examples")
dep = yaml.safe_load((root / "deployment.yml").read_text())
dep["maps"] = [{"id": "ci-map", "title": "Synthetic CI map", "format": "png",
                "min_zoom": 2, "max_zoom": 3,
                "attribution": "Synthetic test fixture"}]
node = yaml.safe_load((root / "nodes/mule-a.yml").read_text())
node.pop("lora_device", None)
(out / "deployment.yml").write_text(yaml.safe_dump(dep))
(out / "node.yml").write_text(yaml.safe_dump(node))
PY
}

# Stop what install.sh --lab left running, then start it again inside an
# isolated namespace and run the same smoke test as the x86 workload job.
smoke() {
  pg_ctlcluster "$(pg_lsclusters -h | cut -d' ' -f1 | head -1)" main stop || true
  rabbitmqctl stop >/dev/null 2>&1 || true
  nginx -s stop 2>/dev/null || true
  sleep 3
  (
    # shellcheck disable=SC1091
    . /etc/fml-ftx/ots.env
    [ -e /var/lib/ots/ca/ftx-browser ] || printf '%s\n' "$OTS_CA_PASSWORD" |
      sh "$FTX/ftx-browser-tls.sh" issue /var/lib/ots/ca ots.ftx.lan
  )
  sh "$FTX/ftx-browser-tls.sh" select /var/lib/ots/ca ots.ftx.lan \
    >/etc/nginx/snippets/ftx-browser-tls.conf
  unshare --mount --net --pid --fork --mount-proc --kill-child \
    /opt/fml-ftx/ots-venv/bin/python test/ftx-2027-iec/offline_smoke.py \
    --secrets /etc/fml-ftx/ots-admin.env --out "$1"
}

install_lab() {
  bash "$FTX/install.sh" --lab --deployment "$OUT/deployment.yml" \
    --node "$OUT/node.yml" --maps "$OUT/maps"
}

case "$MODE" in
  online)
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends python3 python3-yaml python3-pip git \
      ca-certificates curl iproute2 procps util-linux >/dev/null
    git config --global --add safe.directory "$PWD"
    mkdir -p "$OUT/maps"
    inputs
    python3 tools/ftx-mbtiles.py synthetic --bbox=-1,-1,1,1 --zooms=2-3 \
      "$OUT/maps/ci-map.mbtiles"
    # The kit first, while apt still knows little: ftx_freeze.py takes the
    # whole dependency closure either way.
    python3 "$FTX/ftx_freeze.py" kit --out "$OUT/kit" --arch aarch64 --debs
    # The test harness needs pgrep (lab-up.sh), which Raspberry Pi OS Lite
    # has and this container image may not. Test-only, kept out of the kit.
    mkdir -p "$OUT/test-debs/partial"
    : >"$OUT/test-debs/partial/status"
    apt-get -q -y -o Dir::State::status="$OUT/test-debs/partial/status" \
      -o Dir::Cache::archives="$OUT/test-debs" install --download-only procps >/dev/null
    # Every Debian package the install scripts name exists for arm64.
    # shellcheck disable=SC2046
    apt-get install -y -qq $(python3 "$FTX/ftx_freeze.py" packages) >/dev/null
    install_lab
    /opt/fml-ftx/ots-venv/bin/pip freeze >"$OUT/freeze-online.txt"
    smoke "$OUT/smoke-online.json"
    ;;
  offline)
    if ip -j route show default | grep -q dst; then
      echo "a default route exists; run with --network none" >&2
      exit 1
    fi
    (cd "$OUT/kit" && sha256sum -c --quiet SHA256SUMS)
    export DEBIAN_FRONTEND=noninteractive
    apt-get install -y -qq "$OUT"/kit/debs/*.deb "$OUT"/test-debs/*.deb >/dev/null
    git clone -q "$OUT/kit/ftx.bundle" /src
    cd /src
    FML_FTX_KIT="$OUT/kit" bash "$FTX/install.sh" --lab \
      --deployment "$OUT/deployment.yml" --node "$OUT/node.yml" --maps "$OUT/maps"
    /opt/fml-ftx/ots-venv/bin/pip freeze >"$OUT/freeze-offline.txt"
    if ! diff -u "$OUT/freeze-online.txt" "$OUT/freeze-offline.txt"; then
      echo "offline rebuild installed different Python packages" >&2
      exit 1
    fi
    smoke "$OUT/smoke-offline.json"
    ;;
  *)
    echo "usage: pi-arch.sh online|offline OUT" >&2
    exit 2
    ;;
esac
