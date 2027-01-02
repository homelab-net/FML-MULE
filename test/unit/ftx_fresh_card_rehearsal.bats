#!/usr/bin/env bats
# The fresh card rehearsal's driver refuses anything but a rehearsal VM.
# A fake ssh stands in for the machine; nothing leaves this computer.

setup() {
  script="$BATS_TEST_DIRNAME/../ftx-2027-iec/fresh-card-rehearsal.sh"
  bin="$BATS_TEST_TMPDIR/bin"
  mkdir -p "$bin"
  # The fake ssh answers the check with what FAKE_* say, and logs every
  # other command, so a test can see whether anything ran on the machine.
  cat >"$bin/ssh" <<'EOF'
#!/bin/sh
last=
for a in "$@"; do last=$a; done
case $last in
  *systemd-detect-virt*)
    echo "virt=${FAKE_VIRT:-kvm}"
    echo "model=${FAKE_MODEL:-}"
    echo "mark=${FAKE_MARK:-yes}"
    echo "os=debian-13"
    ;;
  *"for d in"*) echo /opt/fml-ftx/src/os/ftx-2027-iec/ftx_teardown.py ;;
  *) echo "$last" >>"$FAKE_LOG" ;;
esac
EOF
  chmod +x "$bin/ssh"
  export PATH="$bin:$PATH" FAKE_LOG="$BATS_TEST_TMPDIR/ran"
  : >"$FAKE_LOG"
}

@test "a rehearsal VM passes the check and gets the Quick start's line" {
  run sh "$script" check rehearsal@vm-host
  [ "$status" -eq 0 ]
  run sh "$script" install rehearsal@vm-host
  [ "$status" -eq 0 ]
  grep -q 'raw.githubusercontent.com/homelab-net/FML-MULE/ftx-2027-iec/os/ftx-2027-iec/bootstrap.sh' "$FAKE_LOG"
}

@test "a machine that is not virtual is refused and nothing runs on it" {
  FAKE_VIRT=none run sh "$script" install user@box
  [ "$status" -ne 0 ]
  [[ "$output" == *"not a virtual machine"* ]]
  [ ! -s "$FAKE_LOG" ]
}

@test "a Raspberry Pi is refused" {
  FAKE_MODEL="Raspberry Pi 4 Model B" run sh "$script" teardown user@box
  [ "$status" -ne 0 ]
  [ ! -s "$FAKE_LOG" ]
}

@test "a VM without the rehearsal mark is refused" {
  FAKE_MARK=no run sh "$script" teardown user@vm
  [ "$status" -ne 0 ]
  [[ "$output" == *"/etc/fml-rehearsal-vm"* ]]
  [ ! -s "$FAKE_LOG" ]
}

@test "a node address is refused before ssh is tried" {
  for dest in user@10.77.0.1 10.77.0.2 user@169.254.77.1; do
    run sh "$script" install "$dest"
    [ "$status" -ne 0 ]
    [[ "$output" == *"node address"* ]]
  done
  [ ! -s "$FAKE_LOG" ]
}

@test "teardown on a rehearsal VM plans first, then runs" {
  run sh "$script" teardown rehearsal@vm-host
  [ "$status" -eq 0 ]
  [ "$(sed -n 1p "$FAKE_LOG")" = "sudo -n python3 '/opt/fml-ftx/src/os/ftx-2027-iec/ftx_teardown.py' plan" ]
  [ "$(sed -n 2p "$FAKE_LOG")" = "sudo -n python3 '/opt/fml-ftx/src/os/ftx-2027-iec/ftx_teardown.py' run --yes" ]
}

@test "the area file must live outside the repository" {
  inside="$BATS_TEST_DIRNAME/area-test-$$.txt"
  printf 'lat=39.2\nlon=-98.4\nname=Example\n' >"$inside"
  run sh "$script" area "$inside"
  rm -f "$inside"
  [ "$status" -ne 0 ]
  [[ "$output" == *"inside the repository"* ]]
  outside="$BATS_TEST_TMPDIR/area.txt"
  printf 'lat=39.2\nlon=-98.4\nname=Example\n' >"$outside"
  run sh "$script" area "$outside"
  [ "$status" -eq 0 ]
  [[ "$output" == *"39.2, -98.4"* ]]
  printf 'lat=north\nlon=-98.4\n' >"$outside"
  run sh "$script" area "$outside"
  [ "$status" -ne 0 ]
}
