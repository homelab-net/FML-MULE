#!/usr/bin/env bats
# install.sh fetches OpenTAKServer's marker pictures, and never stops or waits long
# for them (BB-195). Stand-in for curl.

setup() {
  repo="$BATS_TEST_DIRNAME/../.."
  PREFIX="$BATS_TEST_TMPDIR/prefix" tmp="$BATS_TEST_TMPDIR/tmp" KIT="" OFFLINE=0 ICONS_COMMIT=abc RETRY_WAIT=0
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
  grep -q -- "--speed-time .*-C -" "$BATS_TEST_TMPDIR/calls"
}

@test "a download goes on from where a stalled one stood" {
  curl() {
    while [ "$1" != -o ]; do shift; done
    printf x >>"$2"
    [ "$(stat -c %s "$2")" -eq 9 ]
  }
  download "$tmp/big" https://example.org/big
  [ "$(stat -c %s "$tmp/big")" -eq 9 ]
}

@test "one that gets nowhere stops, and says what to do" {
  curl() { return 28; }
  run download "$tmp/big" https://example.org/big
  [ "$status" -eq 1 ]
  [[ "$output" == *"could not download big. Check the internet"* ]]
}

@test "no download can stand still" {
  [ "$(grep -cE "^ *curl -" "$repo/os/ftx-2027-iec/install.sh")" -eq 1 ]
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
