#!/usr/bin/env bats
# install.sh's OpenTAKServer steps: each flask start costs 17.6 s on a Pi 4, so
# one with nothing to do is not started. Stand-ins for flask and psql.

setup() {
  repo="$BATS_TEST_DIRNAME/../.."
  HERE="$BATS_TEST_TMPDIR/here" OTS_HOME="$BATS_TEST_TMPDIR/ots" site="$BATS_TEST_TMPDIR/site"
  mkdir -p "$HERE" "$OTS_HOME/ca" "$site/migrations/versions" "$BATS_TEST_TMPDIR/bin"
  cp "$repo/os/ftx-2027-iec/ots_schema_head.py" "$HERE/"
  printf 'import os\nopen(os.environ["CALLS"], "a").write("config\\n")\n' >"$HERE/ots_config.py"
  export CALLS="$BATS_TEST_TMPDIR/calls"
  : >"$CALLS"
  printf 'revision = "one"\ndown_revision = None\n' >"$site/migrations/versions/one.py"
  printf 'revision: str = "two"\ndown_revision: str = "one"\n' >"$site/migrations/versions/two.py"
  # The version the database holds; a missing file is a database that fails.
  printf '#!/bin/sh\ncat "%s/db"\n' "$BATS_TEST_TMPDIR" >"$BATS_TEST_TMPDIR/bin/runuser"
  chmod +x "$BATS_TEST_TMPDIR/bin/runuser"
  PATH="$BATS_TEST_TMPDIR/bin:$PATH"
  ots_flask() { printf '%s\n' "$*" >>"$CALLS"; }
  eval "$(sed -n '/^ots_schema_current() {$/,/^}$/p; /^ots_indexes() {$/,/^}$/p; /^ots_steps() {$/,/^}$/p' \
    "$repo/os/ftx-2027-iec/install.sh")"
}

calls() { tr '\n' ',' <"$CALLS"; }

@test "a new node runs every step, in order" {
  ots_steps
  [ "$(calls)" = "ots generate-config,config,db upgrade,ots create-ca," ]
}

@test "a node that has it all starts flask for none of them" {
  touch "$OTS_HOME/config.yml" "$OTS_HOME/ca/ca.pem"
  echo two >"$BATS_TEST_TMPDIR/db"
  ots_steps
  [ "$(calls)" = "config," ]
}

@test "a database one version behind is upgraded" {
  touch "$OTS_HOME/config.yml" "$OTS_HOME/ca/ca.pem"
  echo one >"$BATS_TEST_TMPDIR/db"
  ots_steps
  [ "$(calls)" = "config,db upgrade," ]
}

@test "a database that does not answer is upgraded" {
  touch "$OTS_HOME/config.yml" "$OTS_HOME/ca/ca.pem"
  ots_steps
  [ "$(calls)" = "config,db upgrade," ]
}

@test "two newest versions are not guessed between" {
  touch "$OTS_HOME/config.yml" "$OTS_HOME/ca/ca.pem"
  echo two >"$BATS_TEST_TMPDIR/db"
  printf 'revision = "three"\ndown_revision = "one"\n' >"$site/migrations/versions/three.py"
  ots_steps
  [ "$(calls)" = "config,db upgrade," ]
}

@test "a merge of two versions is the newest" {
  printf 'revision = "three"\ndown_revision = "one"\n' >"$site/migrations/versions/three.py"
  printf 'revision = "four"\ndown_revision = ("two", "three")\n' >"$site/migrations/versions/four.py"
  [ "$(python3 "$HERE/ots_schema_head.py" "$site/migrations/versions")" = four ]
}

@test "the message history has the indexes a connecting phone needs (BB-111)" {
  touch "$OTS_HOME/config.yml" "$OTS_HOME/ca/ca.pem"
  echo two >"$BATS_TEST_TMPDIR/db"
  printf '#!/bin/sh\necho "$*" >>"%s/sql"\ncat "%s/db"\n' "$BATS_TEST_TMPDIR" "$BATS_TEST_TMPDIR" \
    >"$BATS_TEST_TMPDIR/bin/runuser"
  ots_steps
  grep -q "CREATE INDEX IF NOT EXISTS ftx_cot_uid ON cot (uid, id)" "$BATS_TEST_TMPDIR/sql"
  grep -q "CREATE INDEX IF NOT EXISTS ftx_cot_point ON cot (uid, id)" "$BATS_TEST_TMPDIR/sql"
  grep -q "CREATE INDEX IF NOT EXISTS ftx_cot_type ON cot (type, id)" "$BATS_TEST_TMPDIR/sql"
}

@test "a failed step stops the install" {
  ots_flask() { return 1; }
  run bash -c "set -eu; $(declare -f ots_flask ots_schema_current ots_indexes ots_steps); HERE='$HERE' OTS_HOME='$OTS_HOME' site='$site'; ots_steps; echo went on"
  [ "$status" -eq 1 ]
  [[ "$output" != *"went on"* ]]
}
