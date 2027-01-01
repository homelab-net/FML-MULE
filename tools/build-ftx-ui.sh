#!/bin/sh
# Build the FTX browser map: OpenTAKServer-UI at the pinned commit, with
# patch-ots-map.mjs applied. Needs Node 22, Python 3, git and internet access.
#
#   tools/build-ftx-ui.sh SOURCE-FOLDER OUTPUT.zip
#
# SOURCE-FOLDER is a checkout of github.com/brian7704/OpenTAKServer-UI at
# FTX_UI_SOURCE, or a folder that does not exist yet, which is made. The archive
# carries the licence of the pages (GPL-3.0) and where their source is.
#
# To publish a change: raise FTX_UI in os/ftx-2027-iec/install.sh, build, attach
# the archive to a release of that name, and record both digests there.
set -eu
[ $# -eq 2 ] || {
  sed -n '2,13p' "$0" >&2
  exit 2
}
root=$(cd "$(dirname "$0")/.." && pwd)
src=$1
case "$2" in /*) out=$2 ;; *) out=$(pwd)/$2 ;; esac
ftx=$root/os/ftx-2027-iec
commit=$(sed -n 's/^FTX_UI_SOURCE=//p' "$ftx/install.sh")

if [ ! -d "$src" ]; then
  git init -q "$src"
  git -C "$src" fetch -q --depth 1 https://github.com/brian7704/OpenTAKServer-UI "$commit"
  git -C "$src" checkout -q FETCH_HEAD
fi
[ "$(git -C "$src" rev-parse HEAD)" = "$commit" ] || {
  echo "$src is not at $commit" >&2
  exit 1
}
[ -z "$(git -C "$src" status --porcelain --untracked-files=no)" ] || {
  echo "$src already has changes" >&2
  exit 1
}

node "$ftx/patch-ots-map.mjs" "$src"
cd "$src"
node .yarn/releases/yarn-4.12.0.cjs install --immutable
# The steps of the pages' own "build" script (package.json: "ts-appversion --git=. &&
# tsc && vite build"), run one by one. ts-appversion writes
# "versionDate: '${new Date().toISOString()}'" into src/_versions.ts, the time of the
# build, so two builds of one source made two archives (BB-185). The date is set to the
# pinned commit's own, which is the same on every machine.
node .yarn/releases/yarn-4.12.0.cjs ts-appversion --git=.
when=$(TZ=UTC git log -1 --date=iso-strict-local --format=%cd HEAD | sed 's/+00:00$/.000Z/')
sed "s/versionDate: '[^']*'/versionDate: '$when'/" src/_versions.ts >src/_versions.ts.new
mv src/_versions.ts.new src/_versions.ts
grep -q "versionDate: '$when'" src/_versions.ts
# git log(1): "--date=iso-strict-local" shows the date "in strict ISO 8601 format" in the
# local time zone, here UTC, so it ends in +00:00, made Z like new Date().toISOString().
case $when in [0-9][0-9][0-9][0-9]-*T*Z) ;; *)
  echo "unexpected commit date: $when" >&2
  exit 1
  ;;
esac
node .yarn/releases/yarn-4.12.0.cjs tsc
node .yarn/releases/yarn-4.12.0.cjs vite build
cp LICENSE dist/LICENSE.txt
printf '%s\n' "$commit" >dist/.fml-local-maps
cat >dist/SOURCE.txt <<EOF
These pages are OpenTAKServer-UI, licensed under GPL-3.0 (LICENSE.txt).
Source: https://github.com/brian7704/OpenTAKServer-UI at $commit,
changed by patch-ots-map.mjs, ftx-participant.css, ftx-map-tools.ts and ftx-live-video.ts (os/ftx-2027-iec) in
https://github.com/homelab-net/FML-MULE and built by tools/build-ftx-ui.sh.
EOF
# Fixed dates and order, so the same pages always make the same archive.
python3 - dist "$out" <<'PY'
import sys
import zipfile
from pathlib import Path

src, out = Path(sys.argv[1]), sys.argv[2]
with zipfile.ZipFile(out, "w") as archive:
    for path in sorted(p for p in src.rglob("*") if p.is_file()):
        entry = zipfile.ZipInfo(path.relative_to(src).as_posix())
        entry.external_attr = 0o644 << 16
        archive.writestr(entry, path.read_bytes(), zipfile.ZIP_DEFLATED, 9)
PY
sha256sum "$out"
