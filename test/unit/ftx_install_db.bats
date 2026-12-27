#!/usr/bin/env bats
# install.sh's database step, run with a stand-in for runuser and psql. No
# PostgreSQL needed; the password is made up.

setup() {
  install_sh="$BATS_TEST_DIRNAME/../../os/ftx-2027-iec/install.sh"
  bin="$BATS_TEST_TMPDIR/bin"
  mkdir "$bin"
  # Records each command line and what came on standard input; answers no
  # role and no database yet, so every statement runs.
  cat >"$bin/runuser" <<'STUB'
#!/bin/sh
printf '%s\n' "$*" >>"$BATS_TEST_TMPDIR/argv"
[ -t 0 ] || cat >>"$BATS_TEST_TMPDIR/stdin"
STUB
  chmod +x "$bin/runuser"
  password=example0password0not0real
  printf 'SQLALCHEMY_DATABASE_URI=postgresql+psycopg://ots:%s@127.0.0.1/ots\n' \
    "$password" >"$BATS_TEST_TMPDIR/ots.env"
  # The function alone, as install.sh defines it.
  eval "$(sed -n '/^ots_database() {$/,/^}$/p' "$install_sh")"
}

@test "the database password is never on a command line" {
  # proc(5): /proc/<pid>/cmdline, the arguments, is readable by every local
  # user while psql runs.
  PATH="$bin:$PATH" ots_database "$BATS_TEST_TMPDIR/ots.env" </dev/null
  grep -q 'CREATE ROLE ots' "$BATS_TEST_TMPDIR/argv" "$BATS_TEST_TMPDIR/stdin"
  run grep -F "$password" "$BATS_TEST_TMPDIR/argv"
  [ "$status" -eq 1 ]
  grep -qF "PASSWORD '$password'" "$BATS_TEST_TMPDIR/stdin"
}

# A stand-in that refuses one statement as psql does. psql(1), "Exit Status":
# 1 "if a fatal error of its own occurs", 3 "if an error occurred in a script
# and the variable ON_ERROR_STOP was set"; without it a script's error ends
# with 0. "-c" with a refused statement ends with 1.
refuse() {
  cat >"$bin/runuser" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>"$BATS_TEST_TMPDIR/argv"
sql=\$*
[ -t 0 ] || sql="\$sql \$(cat)"
case \$sql in *'$1'*) ;; *) exit 0 ;; esac
case \$* in *' -c '*) exit 1 ;; *ON_ERROR_STOP=1*) exit 3 ;; esac
STUB
}

# install.sh runs with set -eu; the function must end the install.
step() {
  PATH="$bin:$PATH" run bash -euc "$(declare -f ots_database)
    ots_database '$BATS_TEST_TMPDIR/ots.env' </dev/null; echo went on"
  [ "$status" -ne 0 ]
  [[ "$output" != *"went on"* ]]
}

@test "the install stops when the database refuses the role" {
  refuse 'CREATE ROLE'
  step
  run grep -F 'CREATE DATABASE' "$BATS_TEST_TMPDIR/argv"
  [ "$status" -eq 1 ]
}

@test "the install stops when the database refuses to be made" {
  refuse 'CREATE DATABASE'
  step
  run grep -F 'CREATE EXTENSION' "$BATS_TEST_TMPDIR/argv"
  [ "$status" -eq 1 ]
}

@test "a new database keeps its times in UTC, and one with times in it is left alone" {
  # BB-106: times stored in the node's own time zone would be read hours off.
  PATH="$bin:$PATH" ots_database "$BATS_TEST_TMPDIR/ots.env" </dev/null
  grep -qF "ALTER DATABASE ots SET timezone TO 'UTC'" "$BATS_TEST_TMPDIR/argv"
  rm "$BATS_TEST_TMPDIR/argv"
  cat >"$bin/runuser" <<'STUB'
#!/bin/sh
printf '%s\n' "$*" >>"$BATS_TEST_TMPDIR/argv"
case $* in *'SELECT 1'*) echo 1 ;; esac
STUB
  PATH="$bin:$PATH" ots_database "$BATS_TEST_TMPDIR/ots.env" </dev/null
  grep -qF 'pg_database' "$BATS_TEST_TMPDIR/argv"
  run grep -F 'ALTER DATABASE' "$BATS_TEST_TMPDIR/argv"
  [ "$status" -eq 1 ]
}

@test "an install cut short after making the database still sets UTC" {
  cat >"$bin/runuser" <<'STUB'
#!/bin/sh
printf '%s\n' "$*" >>"$BATS_TEST_TMPDIR/argv"
case $* in *alembic_version*) ;; *'SELECT 1'*) echo 1 ;; esac
STUB
  PATH="$bin:$PATH" ots_database "$BATS_TEST_TMPDIR/ots.env" </dev/null
  run grep -F 'CREATE DATABASE' "$BATS_TEST_TMPDIR/argv"
  [ "$status" -eq 1 ]
  grep -qF "ALTER DATABASE ots SET timezone TO 'UTC'" "$BATS_TEST_TMPDIR/argv"
}

@test "the install stops when the database refuses PostGIS" {
  refuse 'CREATE EXTENSION'
  step
}
