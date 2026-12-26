#!/bin/bash
# Install, or remove, the optional HaLow HAT bundle on a Raspberry Pi 4 running
# Raspberry Pi OS (trixie), for a Heltec HT-HC01P HAT with an HC01P V2 card.
#
# Usage:
#   sudo os/ftx-2027-iec/halow-hat/install-on-pi.sh --bundle FILE --bcf FILE \
#        --country CC
#   sudo os/ftx-2027-iec/halow-hat/install-on-pi.sh --folder DIR --country CC
#   sudo os/ftx-2027-iec/halow-hat/install-on-pi.sh --remove
#
#   --bundle   halow-hat-bundle-<release>.tar.gz from build-bundle.sh; a
#              SHA256SUMS file beside it is checked when present
#   --bcf      the card's board configuration file, bcf_HC01P-V2.bin, from
#              Heltec's download site (HT-HC01P_V2/BCF) or copied from
#              /lib/firmware/morse/ on Heltec's OpenWrt image
#   --country  the regulatory country, the region profile's country_code
#              (regions/<id>/profile.yml), e.g. US
#   --folder   a folder with everything a node without internet needs: one
#              halow-hat-bundle-*.tar.gz, halow-programs.tar.gz, one bcf_*.bin
#              and a SHA256SUMS naming all three. Refused if any is missing,
#              not named or changed. install.sh uses this (FML_FTX_HALOW)
#   --check    with the inputs above, check them and this Pi, change nothing
#   --remove   take the HaLow kernel out of the boot configuration; the stock
#              kernel boots again on the next restart
#
# What it changes: adds kernel8-halow.img and the mm610x-spi overlay to
# /boot/firmware, a marked block to /boot/firmware/config.txt, the kernel's
# modules under /lib/modules/<release>-v8-halow+, Morse firmware under
# /lib/firmware/morse, a module option file, and builds morse_cli,
# wpa_supplicant_s1g and hostapd_s1g into /usr/local/sbin (needs internet for
# the build packages). The stock kernel and its modules are left untouched.
#
# EXPERIMENTAL TRACK, docs/experiments/ftx-2027-iec/. UNVERIFIED on hardware.

set -eu

# FTX_HALOW_BOOT points the boot-configuration edits elsewhere, for the tests
# in test/unit/test_ftx_halow_hat.py only. FTX_HALOW_ROOT does the same for
# every other file this installs.
BOOT=${FTX_HALOW_BOOT:-/boot/firmware}
ROOT=${FTX_HALOW_ROOT:-}
CONFIG_TXT=$BOOT/config.txt
MARK_BEGIN='# BEGIN fml-ftx-halow-hat (os/ftx-2027-iec/halow-hat)'
MARK_END='# END fml-ftx-halow-hat'
MODPROBE=$ROOT/etc/modprobe.d/fml-ftx-halow.conf
# The overlay asks for 50 MHz, the driver's own limit. On two Pi 4s with this HAT
# (2026-12-25) the card failed to start at 50 MHz every time, and with the
# driver patch in patches/ started every time at 20 and 25 MHz.
SPI_HZ=20000000
# FTX_HALOW_MODEL is for the same tests.
MODEL=${FTX_HALOW_MODEL:-/proc/device-tree/model}
PROGRAM_NAMES="morse_cli wpa_supplicant_s1g wpa_cli_s1g hostapd_s1g hostapd_cli_s1g"

die() {
  printf 'install-on-pi.sh: %s\n' "$*" >&2
  exit 1
}
say() { printf '\n== %s ==\n' "$*"; }

BUNDLE='' BCF='' COUNTRY='' PROGRAMS='' FOLDER='' REMOVE=0 CHECK=0
while [ $# -gt 0 ]; do
  case "$1" in
    --bundle) BUNDLE=$2 && shift 2 ;;
    --bcf) BCF=$2 && shift 2 ;;
    --country) COUNTRY=$2 && shift 2 ;;
    --programs) PROGRAMS=$2 && shift 2 ;;
    --folder) FOLDER=$2 && shift 2 ;;
    --check) CHECK=1 && shift ;;
    --remove) REMOVE=1 && shift ;;
    *) die "unknown argument $1" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || [ -n "${FTX_HALOW_BOOT:-}" ] || die "run as root"
[ -f "$CONFIG_TXT" ] || die "$CONFIG_TXT not found: not Raspberry Pi OS?"

# set_block [LINES]: config.txt without the marked block, then LINES. The block is
# found by exact line match (the markers contain slashes, so a sed address would
# need escaping). The whole new file is on the card before it takes the old one's
# name: writing into config.txt itself, a power cut could leave it empty or cut off.
set_block() {
  awk -v b="$MARK_BEGIN" -v e="$MARK_END" \
    '$0 == b { skip = 1 } !skip { print } $0 == e { skip = 0 }' \
    "$CONFIG_TXT" >"$CONFIG_TXT.ftx-tmp"
  [ $# -eq 0 ] || printf '%s\n' "$1" >>"$CONFIG_TXT.ftx-tmp"
  sync
  mv -f "$CONFIG_TXT.ftx-tmp" "$CONFIG_TXT"
  sync
}

# only_one PATTERN: the one file in FOLDER matching it.
only_one() {
  found=$(find "$FOLDER" -maxdepth 1 -type f -name "$1")
  [ -n "$found" ] || die "no $1 in $FOLDER"
  [ "$(printf '%s\n' "$found" | wc -l)" -eq 1 ] || die "more than one $1 in $FOLDER"
  printf '%s\n' "$found"
}

if [ "$REMOVE" -eq 1 ]; then
  set_block
  if [ -z "${FTX_HALOW_BOOT:-}" ] || [ -n "$ROOT" ]; then rm -f "$MODPROBE"; fi
  say "removed: the stock kernel boots on the next restart"
  exit 0
fi

if [ -n "$FOLDER" ]; then
  [ -z "$BUNDLE$BCF$PROGRAMS" ] || die "--folder replaces --bundle, --bcf and --programs"
  [ -f "$FOLDER/SHA256SUMS" ] || die "no SHA256SUMS in $FOLDER"
  BUNDLE=$(only_one 'halow-hat-bundle-*.tar.gz')
  PROGRAMS=$(only_one halow-programs.tar.gz)
  BCF=$(only_one 'bcf_*.bin')
  # sha256sum -c says nothing of a file the list leaves out.
  for file in "$BUNDLE" "$PROGRAMS" "$BCF"; do
    awk -v f="$(basename "$file")" '{ n = $2; sub(/^\*/, "", n) } n == f { ok = 1 } END { exit !ok }' \
      "$FOLDER/SHA256SUMS" || die "SHA256SUMS does not name $(basename "$file")"
  done
  (cd "$FOLDER" && sha256sum --check --quiet --strict SHA256SUMS) ||
    die "a file in $FOLDER is missing or changed"
fi

if [ -z "$BUNDLE" ] || [ -z "$BCF" ] || { [ -z "$COUNTRY" ] && [ "$CHECK" -eq 0 ]; }; then
  die "need --bundle, --bcf and --country"
fi
[ -f "$BUNDLE" ] || die "no bundle $BUNDLE"
[ -f "$BCF" ] || die "no board file $BCF"
[ -z "$PROGRAMS" ] || [ -f "$PROGRAMS" ] || die "no programs file $PROGRAMS"
[ -z "$COUNTRY" ] || printf '%s' "$COUNTRY" | grep -Eq '^[A-Z]{2}$' || die "country is two capitals, e.g. US"
[ "$(uname -m)" = aarch64 ] || die "needs 64-bit Raspberry Pi OS"
# The overlay and Heltec's image are for the Pi 4 only (Morse staff: a Pi 5
# needs its own overlays, community.morsemicro.com topic 88).
tr -d '\0' <"$MODEL" | grep -q 'Raspberry Pi 4' ||
  die "the HT-HC01P overlay here is for a Raspberry Pi 4"

sums="$(dirname "$BUNDLE")/SHA256SUMS"
if [ -f "$sums" ]; then
  (cd "$(dirname "$BUNDLE")" && sha256sum -c --ignore-missing SHA256SUMS) ||
    die "bundle checksum mismatch"
fi

work=$(mktemp -d)
WAS_ON=0
at_exit() {
  rm -rf "$work"
  [ "$WAS_ON" -eq 0 ] || printf 'install-on-pi.sh: %s\n' \
    "HaLow was on and is now off: from the next restart this node has no HaLow, until this succeeds" >&2
}
trap at_exit EXIT
tar -C "$work" -xzf "$BUNDLE"
[ -f "$work/BUNDLE" ] || die "not a halow-hat bundle"
KVER=$(sed -n 's/^kernel=//p' "$work/BUNDLE")
if [ -z "$KVER" ] || [ ! -d "$work/lib/modules/$KVER" ]; then
  die "bundle has no modules for $KVER"
fi
# Without the driver patch the card did not start (README, "Card start failures").
grep -q '^driver_patches=.' "$work/BUNDLE" ||
  die "this bundle was built before the driver fix: build it again with build-bundle.sh"
if [ "$CHECK" -eq 1 ]; then
  say "HaLow files checked: kernel $KVER, $(basename "$BCF")"
  exit 0
fi

# The programs come before anything that changes how the node starts: a node
# without internet stops here with its stock kernel still in charge (BB-24).
programs=$work/programs
install -d "$programs"
if [ -n "$PROGRAMS" ]; then
  say "HaLow programs from $PROGRAMS"
  tar -C "$programs" -xzf "$PROGRAMS"
else
  say "morse_cli, wpa_supplicant_s1g and hostapd_s1g (native build)"
  apt-get update -q
  apt-get install -y -q build-essential pkg-config libnl-3-dev libnl-genl-3-dev \
    libnl-route-3-dev libssl-dev iw
  tar -C "$work" -xzf "$work/src/morse_cli.tar.gz"
  make -C "$work/morse_cli" -j"$(nproc)" CONFIG_MORSE_TRANS_NL80211=1 \
    CONFIG_MORSE_USB=0
  install -m 0755 "$work/morse_cli/morse_cli" "$programs/morse_cli"
  tar -C "$work" -xzf "$work/src/hostap.tar.gz"
  # Options from Morse's OpenWrt wpa_supplicant_s1g package, less OpenWrt's ubus,
  # plus CONFIG_MESH for 802.11s (CONFIG_MORSE_WPA_SUPPLICANT_S1G_MESH_NETWORKING).
  # DPP is left out: its code uses OpenSSL calls deprecated in 3.0, which the
  # build treats as errors (seen compiling 1.17.9 on 2026-12-13).
  for part in wpa_supplicant hostapd; do
    dir="$work/hostap/$part"
    cp "$dir/defconfig" "$dir/.config"
    for opt in CONFIG_DRIVER_NL80211 CONFIG_LIBNL32 CONFIG_IEEE80211W CONFIG_SAE \
      CONFIG_MESH CONFIG_AP CONFIG_CTRL_IFACE CONFIG_IEEE80211N CONFIG_IEEE80211AC \
      CONFIG_DEBUG_FILE; do
      sed -i "s/^#\s*$opt=y/$opt=y/" "$dir/.config"
      grep -q "^$opt=y" "$dir/.config" || printf '%s=y\n' "$opt" >>"$dir/.config"
    done
    sed -i 's/^\(CONFIG_DPP[0-9]*=y\)/#\1/' "$dir/.config"
    make -C "$dir" -j"$(nproc)"
  done
  # Morse's tree names its binaries with an _s1g suffix already.
  for bin in wpa_supplicant/wpa_supplicant_s1g wpa_supplicant/wpa_cli_s1g \
    hostapd/hostapd_s1g hostapd/hostapd_cli_s1g; do
    install -m 0755 "$work/hostap/$bin" "$programs/$(basename "$bin")"
  done
fi
for name in $PROGRAM_NAMES; do
  [ -x "$programs/$name" ] || die "no program $name"
  # Built on another Pi, a program can need a library this one does not have.
  if ldd "$programs/$name" | grep "not found"; then
    die "$name needs a library this node does not have"
  fi
done

say "kernel $KVER, overlay, modules, firmware"
# On a node that has HaLow already, a power cut while these are copied would
# leave config.txt naming half a kernel. So the stock kernel is in charge first,
# and the block goes back once every file is on the card.
if grep -qxF "$MARK_BEGIN" "$CONFIG_TXT"; then WAS_ON=1; fi
set_block
install -m 0644 "$work/boot/firmware/kernel8-halow.img" "$BOOT/kernel8-halow.img"
install -m 0644 "$work/boot/firmware/overlays/mm610x-spi.dtbo" \
  "$BOOT/overlays/mm610x-spi.dtbo"
install -d "$ROOT/lib/modules" "$ROOT/lib/firmware/morse" "$ROOT/usr/local/sbin" "$(dirname "$MODPROBE")"
rm -rf "$ROOT/lib/modules/${KVER:?}"
cp -a "$work/lib/modules/$KVER" "$ROOT/lib/modules/$KVER"
install -m 0644 "$work/lib/firmware/morse/"* "$ROOT/lib/firmware/morse/"
install -m 0644 "$BCF" "$ROOT/lib/firmware/morse/$(basename "$BCF")"
printf '# FTX 2027 experimental HaLow HAT (os/ftx-2027-iec/halow-hat)\noptions morse bcf=%s country=%s spi_clock_speed=%s\n' \
  "$(basename "$BCF")" "$COUNTRY" "$SPI_HZ" >"$MODPROBE"

for name in $PROGRAM_NAMES; do
  install -m 0755 "$programs/$name" "$ROOT/usr/local/sbin/$name"
done
sync

say "boot configuration"
# Raspberry Pi config.txt documentation: "kernel ... the alternative filename
# on the boot partition for loading the kernel"; the [pi4] filter limits it to
# a Pi 4. auto_initramfs is turned off because this kernel ships no initramfs
# and boots the SD card with built-in drivers.
set_block "$MARK_BEGIN
[pi4]
kernel=kernel8-halow.img
auto_initramfs=0
dtparam=spi=on
dtoverlay=mm610x-spi
[all]
$MARK_END"
WAS_ON=0

# For a node with no internet: copy this file there and pass it as --programs.
if [ -z "$PROGRAMS" ]; then
  tar -C "$programs" -czf "$(dirname "$BUNDLE")/halow-programs.tar.gz" .
  printf 'Programs for another Pi 4: %s\n' "$(dirname "$BUNDLE")/halow-programs.tar.gz"
fi

say "installed: reboot, then follow the bench test in os/ftx-2027-iec/halow-hat/README.md"
printf 'To go back to the stock kernel: %s --remove, then reboot.\n' "$0"
