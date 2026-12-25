#!/bin/bash
# Build the optional HaLow HAT bundle for an FTX 2027 node: a Raspberry Pi 4
# kernel carrying Morse Micro's patches, the Morse MM6108 driver, its firmware
# and the SPI overlay, plus the sources of morse_cli and Morse's hostap for the
# node to compile natively.
#
# Usage:
#   os/ftx-2027-iec/halow-hat/build-bundle.sh WORKDIR
#
# Runs on an x86_64 Debian or Ubuntu machine with a cross compiler
# (gcc-aarch64-linux-gnu bc bison flex libssl-dev libelf-dev make
# device-tree-compiler kmod git), or natively on a Raspberry Pi 4 (slower).
# It needs internet. It writes WORKDIR/halow-hat-bundle-<release>.tar.gz and a
# SHA256SUMS file beside it. Nothing here touches the machine it runs on.
#
# EXPERIMENTAL TRACK, docs/experiments/ftx-2027-iec/. UNVERIFIED on hardware.
# Every pinned commit was read from github.com/MorseMicro on 2026-12-13.

set -eu

# --- pinned inputs -----------------------------------------------------------
# Morse release 1.17.9: the set Morse's own EKH01 OpenWrt 2.11.13 runs, and the
# one Heltec's V2 board configuration file (BCF) was reported working with
# (beyondlogic.org, 2026-07-04). The kernel branch is the matching
# mm/rpi-6.12.21/1.17.x of Morse's Raspberry Pi kernel fork.
RELEASE=1.17.9
KERNEL_REPO=https://github.com/MorseMicro/rpi-linux
KERNEL_COMMIT=372414fd42cdd4d8bfcf888cac62db9da947fdb6
DRIVER_REPO=https://github.com/MorseMicro/morse_driver
DRIVER_COMMIT=7a636e45833a5855bab20da72eb037562578c866
FIRMWARE_REPO=https://github.com/MorseMicro/morse-firmware
FIRMWARE_COMMIT=ea18605f53387281c1029ea9eb8e0de2bda7bae2
HOSTAP_REPO=https://github.com/MorseMicro/hostap
HOSTAP_COMMIT=beed5f8c827fa4b6dc77ec9d467c84cdee50fdda
MORSECLI_REPO=https://github.com/MorseMicro/morse_cli
MORSECLI_COMMIT=8f06222bee104327b5f09a9339f24bac1ef3420d
# Kept apart from the stock kernel's modules, so both kernels stay bootable.
LOCALVERSION=-v8-halow

die() {
  printf 'build-bundle.sh: %s\n' "$*" >&2
  exit 1
}
say() { printf '\n== %s ==\n' "$*"; }

[ $# -eq 1 ] || die "usage: build-bundle.sh WORKDIR"
WORK=$(mkdir -p "$1" && cd "$1" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)

case "$(uname -m)" in
  aarch64) CROSS='' ;;
  x86_64)
    CROSS=aarch64-linux-gnu-
    command -v "${CROSS}gcc" >/dev/null || die "install gcc-aarch64-linux-gnu"
    ;;
  *) die "unsupported build machine $(uname -m)" ;;
esac
for tool in git make bc bison flex dtc depmod; do
  command -v "$tool" >/dev/null || die "missing $tool"
done
JOBS=$(nproc)

# fetch NAME REPO COMMIT: one commit, shallow, into WORK/src/NAME.
fetch() {
  dir="$WORK/src/$1"
  if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)" = "$3" ]; then
    return 0
  fi
  rm -rf "${WORK:?}/src/$1"
  git init -q "$dir"
  # A named remote, because the driver's submodule URL is relative to it.
  git -C "$dir" remote add origin "$2"
  git -C "$dir" fetch -q --depth 1 origin "$3"
  git -C "$dir" checkout -q FETCH_HEAD
  [ "$(git -C "$dir" rev-parse HEAD)" = "$3" ] || die "$1 is not at $3"
}

say "sources at Morse release $RELEASE"
fetch linux "$KERNEL_REPO" "$KERNEL_COMMIT"
fetch morse_driver "$DRIVER_REPO" "$DRIVER_COMMIT"
git -C "$WORK/src/morse_driver" submodule -q update --init --depth 1
# Our fixes to the driver, from a clean tree each time so a second run applies
# them once. Each patch file says why it is needed and where it came from.
git -C "$WORK/src/morse_driver" checkout -q -- .
for patch in "$HERE"/patches/*.patch; do
  git -C "$WORK/src/morse_driver" apply "$patch" || die "$(basename "$patch") does not apply"
done
fetch morse-firmware "$FIRMWARE_REPO" "$FIRMWARE_COMMIT"
fetch hostap "$HOSTAP_REPO" "$HOSTAP_COMMIT"
fetch morse_cli "$MORSECLI_REPO" "$MORSECLI_COMMIT"

K="$WORK/src/linux"
KMAKE() { make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" -j"$JOBS" "$@"; }

say "kernel (bcm2711_defconfig, Morse patches)"
KMAKE bcm2711_defconfig
"$K/scripts/config" --file "$K/.config" --set-str LOCALVERSION "$LOCALVERSION"
KMAKE olddefconfig
KMAKE Image modules dtbs
KVER=$(KMAKE -s --no-print-directory kernelrelease)

say "Morse driver $RELEASE for $KVER"
# Flags as Morse's OpenWrt package sets them for an SPI part
# (morse-feed kernel/morse_driver/Makefile). The country is set at load time
# by the module option the installer writes, from the region profile.
# KERNEL_SRC is required: the driver's Makefile adds -I$(KERNEL_SRC), and
# empty it swallows the next flag (-DCONFIG_MORSE_SPI), which then fails the
# build on missing prototypes.
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" -j"$JOBS" KERNEL_SRC="$K" \
  M="$WORK/src/morse_driver" MORSE_TRACE_PATH="$WORK/src/morse_driver" \
  CONFIG_WLAN_VENDOR_MORSE=m CONFIG_MORSE_SPI=y CONFIG_MORSE_USER_ACCESS=y \
  CONFIG_MORSE_VENDOR_COMMAND=y CONFIG_MORSE_RC=y modules

say "staging"
STAGE="$WORK/stage"
rm -rf "${STAGE:?}"
mkdir -p "$STAGE/boot/firmware/overlays" "$STAGE/lib/firmware/morse" "$STAGE/src"
cp "$K/arch/arm64/boot/Image" "$STAGE/boot/firmware/kernel8-halow.img"
dtc -@ -q -I dts -O dtb -o "$STAGE/boot/firmware/overlays/mm610x-spi.dtbo" \
  "$HERE/mm610x-spi-overlay.dts"
KMAKE INSTALL_MOD_PATH="$STAGE" INSTALL_MOD_STRIP=1 modules_install
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$WORK/src/morse_driver" \
  KERNEL_SRC="$K" INSTALL_MOD_PATH="$STAGE" INSTALL_MOD_STRIP=1 modules_install
rm -f "$STAGE/lib/modules/$KVER/build" "$STAGE/lib/modules/$KVER/source"
depmod -b "$STAGE" "$KVER"
cp "$WORK/src/morse-firmware/firmware/mm6108.bin" "$STAGE/lib/firmware/morse/"
cp "$WORK/src/morse-firmware/firmware/LICENSE" "$STAGE/lib/firmware/morse/LICENSE.mm6108"
for name in hostap morse_cli; do
  tar -C "$WORK/src" --exclude=.git -czf "$STAGE/src/$name.tar.gz" "$name"
done
printf 'release=%s\nkernel=%s\nkernel_commit=%s\ndriver_commit=%s\ndriver_patches=%s\n' \
  "$RELEASE" "$KVER" "$KERNEL_COMMIT" "$DRIVER_COMMIT" \
  "$(cd "$HERE/patches" && echo *.patch)" >"$STAGE/BUNDLE"

# The kernel compresses modules (bcm2711_defconfig sets xz), so match either.
for ko in morse dot11ah; do
  find "$STAGE/lib/modules/$KVER" -name "$ko.ko*" | grep -q . || die "$ko.ko was not built"
done

OUT="$WORK/halow-hat-bundle-$RELEASE.tar.gz"
tar -C "$STAGE" -czf "$OUT" .
(cd "$WORK" && sha256sum "$(basename "$OUT")" >SHA256SUMS)
say "done"
cat "$WORK/SHA256SUMS"
