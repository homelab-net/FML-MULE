#!/usr/bin/env bats
# install.sh fetches OpenTAKServer's marker pictures, and never stops or waits long
# for them (BB-195). Stand-in for curl.

setup() {
  repo="$BATS_TEST_DIRNAME/../.."
  PREFIX="$BATS_TEST_TMPDIR/prefix" tmp="$BATS_TEST_TMPDIR/tmp" KIT="" OFFLINE=0 ICONS_COMMIT=abc
  mkdir -p "$PREFIX" "$tmp"
  ICONS_SHA256=$(printf pictures | sha256sum | cut -d' ' -f1)
  sent=pictures
  curl() {
    printf '%s\n' "$*" >>"$BATS_TEST_TMPDIR/calls"
    while [ "$1" != -o ]; do shift; done
    [ -n "$sent" ] && printf '%s' "$sent" >"$2"
  }
  eval "$(sed -n '/^download() {$/,/^}$/p; /^icons() {$/,/^}$/p' "$repo/os/ftx-2027-iec/install.sh")"
}

@test "they are fetched once, and not from a connection that stands still" {
  icons
  icons
  [ "$(cat "$PREFIX/iconsets.sqlite")" = pictures ]
  [ "$(wc -l <"$BATS_TEST_TMPDIR/calls")" -eq 1 ]
  grep -q -- "--speed-time .*--retry" "$BATS_TEST_TMPDIR/calls"
}

@test "no download can stand still" {
  [ "$(grep -cE "^ *curl " "$repo/os/ftx-2027-iec/install.sh")" -eq 1 ]
}

@test "without internet the install goes on" {
  sent=""
  run icons
  [ "$status" -eq 0 ]
  [[ "$output" == *"no marker pictures"* ]]
  [ ! -e "$PREFIX/iconsets.sqlite" ]
}

@test "another file is not used" {
  sent=changed
  run icons
  [ "$status" -eq 0 ]
  [ ! -e "$PREFIX/iconsets.sqlite" ]
}

@test "a takeover does not wait for them" {
  OFFLINE=1
  icons
  [ ! -e "$BATS_TEST_TMPDIR/calls" ]
}

@test "an offline kit brings them" {
  KIT="$BATS_TEST_TMPDIR/kit"
  mkdir "$KIT"
  printf pictures >"$KIT/iconsets.sqlite"
  icons
  [ "$(cat "$PREFIX/iconsets.sqlite")" = pictures ]
  [ ! -e "$BATS_TEST_TMPDIR/calls" ]
}
