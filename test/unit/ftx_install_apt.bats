#!/usr/bin/env bats
# A fresh Debian updates itself just after its first start: the install waits for it
# instead of stopping (BB-196). Stand-in for apt-get.

setup() {
  repo="$BATS_TEST_DIRNAME/../.."
  mkdir "$BATS_TEST_TMPDIR/bin"
  cat >"$BATS_TEST_TMPDIR/bin/apt-get" <<'EOF'
#!/bin/sh
echo x >>"$CALLS"
if [ "$(wc -l <"$CALLS")" -le "$BUSY" ]; then
  echo "E: ${SAYS:-Could not get lock /var/lib/apt/lists/lock. It is held by process 829}"
  exit 100
fi
echo updated
EOF
  chmod +x "$BATS_TEST_TMPDIR/bin/apt-get"
  PATH="$BATS_TEST_TMPDIR/bin:$PATH" APT_WAIT=0
  export CALLS="$BATS_TEST_TMPDIR/calls" BUSY=3
}

take() {
  eval "$(sed -n '/^apt_update() {$/,/^}$/p' "$repo/os/ftx-2027-iec/$1")"
}

@test "both scripts wait for Debian's own update, and say so once" {
  for script in bootstrap.sh install.sh; do
    rm -f "$CALLS"
    take "$script"
    run apt_update
    [ "$status" -eq 0 ]
    [ "$(grep -c "Waiting for it" <<<"$output")" -eq 1 ]
    [[ "$output" == *updated ]]
  done
}

@test "another failure stops at once and is shown" {
  export SAYS="no internet"
  take install.sh
  run apt_update
  [ "$status" -ne 0 ]
  [[ "$output" == *"no internet"* ]]
  [ "$(wc -l <"$CALLS")" -eq 1 ]
}

@test "every install waits for dpkg" {
  grep -q "^echo 'DPkg::Lock::Timeout \"600\";' >/etc/apt/apt.conf.d/" "$repo/os/ftx-2027-iec/install.sh"
  grep -q "apt-get install -oDPkg::Lock::Timeout=600" "$repo/os/ftx-2027-iec/bootstrap.sh"
  ! grep -hE "^[^#]*apt-get update" "$repo"/os/ftx-2027-iec/{install,bootstrap}.sh | grep -v "said="
}
