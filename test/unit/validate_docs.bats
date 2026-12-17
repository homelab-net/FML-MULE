#!/usr/bin/env bats
# Tests for tools/validate-docs.sh, tools/gen-status.sh and
# tools/gen-traceability.sh.
#
# A test that only confirms a checker passes on a clean tree tells you nothing:
# a script that exits zero unconditionally would pass it. Every check below is
# also tested by PLANTING A VIOLATION in a temporary copy of the repository and
# asserting the check catches it.
#
# That matters more than usual here, because these checks are the only thing
# enforcing several rules that are otherwise a matter of discipline:
# identifier permanence, evidence-backed closure, the fork ledger, and
# digest-pinned container images.

setup() {
  REPO="$BATS_TEST_DIRNAME/../.."
  REPO="$(cd "$REPO" && pwd)"
  export REPO
}

# Make a throwaway copy of the repository, so a planted violation can never
# touch the working tree. Copies the tracked tree only.
make_sandbox() {
  SANDBOX="$BATS_TEST_TMPDIR/repo"
  mkdir -p "$SANDBOX"
  ( cd "$REPO" && git ls-files -z ) |
    ( cd "$REPO" && xargs -0 tar -cf - ) |
    ( cd "$SANDBOX" && tar -xf - )
  export SANDBOX
}

# --- clean tree -------------------------------------------------------------

@test "validate-docs passes on the repository as committed" {
  run sh "$REPO/tools/validate-docs.sh" "$REPO"
  [ "$status" -eq 0 ]
  [[ "$output" == *"All documentation checks passed."* ]]
}

@test "gen-status --check confirms STATUS.md is not stale" {
  run sh "$REPO/tools/gen-status.sh" --check
  [ "$status" -eq 0 ]
}

@test "gen-traceability --check passes with no untraced requirement" {
  run sh "$REPO/tools/gen-traceability.sh" --check
  [ "$status" -eq 0 ]
}

# --- planted violations -----------------------------------------------------

@test "validate-docs allows an empty evidence directory to claim no contents" {
  make_sandbox
  target="$SANDBOX/docs/evidence/TBR-HW-01"
  [ -z "$(find "$target" -type f ! -name README.md | head -1)" ]
  grep -qF '**Current contents:** none.' "$target/README.md"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -eq 0 ]
}

@test "validate-docs catches an evidence README that claims no contents" {
  make_sandbox
  target="$SANDBOX/docs/evidence/TBR-HW-01"
  grep -qF '**Current contents:** none.' "$target/README.md"
  # Put the artifact in a child directory too: a top-level-only check would
  # miss archived datasheets, which are evidence under the same index.
  mkdir -p "$target/datasheets"
  printf '# Synthetic test artifact\n' > "$target/datasheets/README.md"
  printf 'Synthetic test artifact, not a hardware reading.\n' > "$target/datasheets/sample.txt"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
  [[ "$output" == *"TBR-HW-01/README.md claims no contents but evidence artifacts exist"* ]]
}

@test "validate-docs detects an ADR missing a required section" {
  make_sandbox
  # Remove the "## Accepted cost" section from one ADR.
  target="$SANDBOX/docs/adr/FML-ADR-021-single-primary-compute-element.md"
  sed -i 's/^## Accepted cost$/## Cost we accept/' "$target"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects a missing remediation findings register" {
  make_sandbox
  rm "$SANDBOX/docs/findings/register.yml"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
  [[ "$output" == *"cannot read findings register"* ]]
  [[ "$output" == *"remediation findings register"* ]]
}

@test "validate-docs detects an evidence artifact clobbered into its README" {
  make_sandbox
  # An unrelated commit once overwrote an evidence artifact with a copy of its
  # directory README, losing closure-gate analysis for five commits. Reproduce
  # that shape: an artifact that is now identical to the directory README.
  cp "$SANDBOX/docs/evidence/TBR-TAK-01/README.md" \
    "$SANDBOX/docs/evidence/TBR-TAK-01/2026-08-27-state-classification-analysis.md"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
  [[ "$output" == *"copy of its directory README"* ]]
}

@test "validate-docs detects a duplicated ADR identifier" {
  make_sandbox
  # Identifiers are permanent and never reused. Copy one onto a new filename
  # keeping the original id in frontmatter.
  cp "$SANDBOX/docs/adr/FML-ADR-021-single-primary-compute-element.md" \
    "$SANDBOX/docs/adr/FML-ADR-021-duplicate-identifier.md"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects an ADR citing a trade that does not exist" {
  make_sandbox
  target="$SANDBOX/docs/adr/FML-ADR-022-host-operating-system-family.md"
  sed -i 's/^trades: \[TBR-LINUX-01, TBR-HW-01\]$/trades: [TBR-LINUX-01, TBR-NOSUCH-99]/' "$target"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects an ADR with a status outside the vocabulary" {
  make_sandbox
  target="$SANDBOX/docs/adr/FML-ADR-024-802-11s-batman-adv-baseline-ip-manet.md"
  # Replace whatever status this ADR currently carries, rather than one
  # particular value. Naming SELECTED here meant the test silently stopped
  # planting anything the day FML-ADR-053 superseded this ADR: the sed matched
  # nothing, the tree stayed valid, and the check could not fire.
  sed -i 's/^status: .*$/status: PROBABLY FINE/' "$target"
  grep -q '^status: PROBABLY FINE$' "$target"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects a trade closed without evidence" {
  make_sandbox
  # A trade does not close on document wording alone.
  #
  # The trade is chosen at run time rather than named. This test used to close
  # TBR-NET-01, which had no evidence when it was written and acquired some
  # later, at which point closing it stopped being a violation and the test
  # failed for a reason that had nothing to do with the check.
  target=""
  for candidate in "$SANDBOX"/docs/trades/TBR-*.md; do
    id=$(basename "$candidate" | cut -d- -f1-3)
    files=$(find "$SANDBOX/docs/evidence/$id" -type f ! -name README.md 2>/dev/null | wc -l)
    if [ "$files" -eq 0 ] && grep -q '^status: OPEN$' "$candidate"; then
      target="$candidate"
      break
    fi
  done
  [ -n "$target" ] || skip "every open trade now has evidence"
  sed -i 's/^status: OPEN$/status: CLOSED/' "$target"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects a carried patch with no fork ledger entry" {
  make_sandbox
  # Every carried patch is a liability with a name attached. The failure this
  # catches is otherwise silent: a patch lands, works, and is forgotten.
  cat > "$SANDBOX/os/kernel/patches/0001-planted-test-patch.patch" <<'PATCH'
--- a/placeholder
+++ b/placeholder
@@ -0,0 +1 @@
+planted by a test
PATCH

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects a container image referenced by mutable tag" {
  make_sandbox
  printf 'Image=quay.io/planted/service:latest\n' \
    > "$SANDBOX/services/quadlets/planted-test.container"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs accepts a container image referenced by digest" {
  make_sandbox
  digest="sha256:0000000000000000000000000000000000000000000000000000000000000000"
  printf 'Image=quay.io/planted/service@%s\n' "$digest" \
    > "$SANDBOX/services/quadlets/planted-test.container"
  # GAP-02 requires every loadable unit to have exactly one enabled catalog
  # owner. Keep this positive fixture valid for that independent rule so it
  # isolates the immutable-image check it was written to exercise.
  cat >> "$SANDBOX/services/catalog/catalog.yml" <<'YAML'

  - name: planted-test
    enabled: true
    aliases: []
    unit: planted-test.container
    purpose: Synthetic digest-validation fixture.
    image: quay.io/planted/service@sha256:0000000000000000000000000000000000000000000000000000000000000000
    upstream:
      project: Synthetic test fixture
      url: https://example.invalid/source
      license: test-only
    rootless: TBD
    resource_envelope: TBD
    exposed_to: [node]
    durable_state: TBD
    recovery: TBD
    region_dependency: false
    adr: FML-ADR-078
YAML

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -eq 0 ]
}

# --- vendored directories ---------------------------------------------------
#
# tools/install-deps.sh creates a virtualenv at .venv, which .gitignore has
# always declared. Its site-packages tree trips the two checks that walk the
# filesystem rather than the tracked file list: every directory needs a README
# (check 12), and nothing may reference a container image by mutable tag
# (check 9). ansible-lint really does ship JSON schemas that do the latter.
#
# Planted rather than trusted to be absent, because the failure it guards
# against is a contributor installing the documented toolchain and being told
# their untouched tree has four hundred defects. Both halves are planted in one
# test: they are one rule, and a second test saying the same thing would make
# both easier to ignore.

@test "validate-docs ignores a virtualenv in the working tree" {
  make_sandbox
  vendored="$SANDBOX/.venv/lib/python3.13/site-packages/planted"
  mkdir -p "$vendored/schemas"
  # A registry hostname outside the example.* exemption, so this line would
  # fail check 9 if the virtualenv were scanned.
  printf 'image: registry.planted.net/planted/tool:latest\n' \
    > "$vendored/schemas/planted.json"
  # A directory with no README, so this would fail check 12 the same way.
  printf 'planted\n' > "$vendored/notes.md"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -eq 0 ]
  [[ "$output" == *"All documentation checks passed."* ]]
}

@test "validate-docs detects an open trade with no ITEP campaign" {
  make_sandbox
  # A trade with no plan to close it is a trade that will not close. The plan
  # must not be allowed to fall silently behind the register.
  sh -c "cd '$SANDBOX' && sh tools/new-trade.sh RF 'Planted uncovered question'"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects a blocked service that hides what mule/ already does" {
  make_sandbox
  # FML-ADR-052. The failure this catches is a reader arriving at a directory
  # whose README says it contains nothing else, and concluding that none of the
  # component has been written, when a decision function in mule/ already
  # implements part of it. Strip every mention of the module from the blocked
  # README and the pairing must be reported.
  sed -i 's|mule/status\.py|that module|g' \
    "$SANDBOX/services/status-aggregator/README.md"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
  [[ "$output" == *"does not name mule/status.py"* ]]
}

@test "validate-docs does not pair a blocked service with mule/ through FML-ADR-052 itself" {
  make_sandbox
  # The rule ADR is cited by every blocked README that carries a cross-reference
  # and by every mule/ module that declares which conditions it meets. Pairing
  # on it would demand a link between all of them, which is a false link: the
  # exact defect shape this repository has recorded twice. Cite it from a
  # blocked README that has no other reason to name a module, and the check must
  # stay quiet.
  printf '\nSee `FML-ADR-052` for the boundary rule.\n' \
    >> "$SANDBOX/services/gateways/README.md"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -eq 0 ]
}

@test "validate-docs detects the mesh interface bridged with an uplink" {
  make_sandbox
  # FML-ADR-056. A loop needs the mesh interface in a bridge AND a second path
  # outside the mesh. Both halves on one line is the loop condition.
  printf '\n  bridge_ports: bat0 eth0\n' >> "$SANDBOX/os/ansible/site.yml"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
  [[ "$output" == *"FML-ADR-056"* ]]
}

@test "validate-docs detects a bridge written as a structured list" {
  make_sandbox
  # netplan and friends put the keyword on one line and the members on
  # another. Requiring a bridge keyword in the filter passed this silently,
  # while the check's own comment claimed it did not. Caught by watching it.
  printf '\n      interfaces: [bat0, eth0]\n' >> "$SANDBOX/os/ansible/site.yml"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
}

@test "validate-docs detects the forbidden bridge built by a shell script" {
  make_sandbox
  # Configuration is not only declarative. A script that bridges the mesh
  # interface with an uplink builds the loop FML-ADR-056 forbids just as
  # surely as a .conf that declares it, and the check used to read only os/
  # and only declarative files, so nothing looked.
  cat > "$SANDBOX/test/bench/planted-loop.sh" <<'SH'
#!/bin/sh
ip link add name br-field type bridge
ip link set bat0 master br-field
ip link set eth0 master br-field
SH

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
  [[ "$output" == *"across separate lines"* ]]
}

@test "validate-docs allows the access point bridged to the mesh interface" {
  make_sandbox
  # THE ARCHITECTURE, not a violation. SAD section 4.3 bridges local EUD access
  # into the BATMAN domain so peer ATAK multicast traverses the mesh. The first
  # version of this check forbade it, which would have fired the first time
  # anyone implemented the design. A check that fires on correct configuration
  # teaches people to work around checks.
  printf '\n  bridge_ports: bat0 wlan_ap0\n' >> "$SANDBOX/os/ansible/site.yml"
  sed -i 's/^bridge=TBD$/bridge=br-field/' "$SANDBOX/os/config/hostapd.conf.template"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -eq 0 ]
}

@test "validate-docs allows a wired link joined to the mesh with batctl" {
  make_sandbox
  # FML-ADR-056 requires a wired link carrying field traffic to join the mesh
  # rather than the bridge, because batman-adv does its own loop-free path
  # selection. That line names the mesh interface and an uplink together, so a
  # naive check fires on the very fix the ADR mandates.
  printf '\n  batctl meshif bat0 interface add eth0\n' >> "$SANDBOX/os/ansible/site.yml"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -eq 0 ]
}

# --- generated files do not depend on the contributor's locale ----------------
#
# sort order is locale-dependent. Under en_US.UTF-8 punctuation and case are
# largely ignored, so `docs/glossary.md` sorts before `docs/NON-GOALS.md` and
# `.github/` moves; under C they do not. The generators feed files that are
# committed and checked for drift, so an unpinned sort means a contributor on
# an ordinary desktop regenerates a few hundred lines they never touched and
# CI fails on drift they cannot explain. It is the same shape as a green run
# that checked nothing: the tool, not the tree, was wrong.

# --- roadmap state lives in one place ----------------------------------------
#
# docs/ROADMAP-DEV.md wrote each item's state twice, in the item and in the
# sequencing prose, and was corrected three times in two days because finishing
# anything invalidated both. The State line is now the single source and check
# 19 fails when one goes missing.
#
# The first version of that check could not fail: its awk replaced a pending
# heading before anything tested it, so a missing State line was overwritten
# and never reported. This test is why that was found.

@test "validate-docs detects a roadmap item with no state line" {
  make_sandbox
  # Delete the first State marker. The check looks for the marker, so removing
  # that one line is the whole violation.
  sed -i "0,/^\*\*State:\*\*/{/^\*\*State:\*\*/d}" "$SANDBOX/docs/ROADMAP-DEV.md"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]
  [[ "$output" == *"has no **State:** line"* ]]
}

@test "gen-decision-index is stable across locales" {
  if ! locale -a 2>/dev/null | grep -qi '^en_US\.utf8$'; then
    skip "en_US.UTF-8 not available on this machine"
  fi
  LC_ALL=en_US.UTF-8 run sh "$REPO/tools/gen-decision-index.sh" --check
  [ "$status" -eq 0 ]
}

@test "gen-decision-index ignores local build artifacts" {
  make_sandbox
  mkdir -p "$SANDBOX/build/lib/mule"
  printf '%s\n' '# FML-ADR-083' >"$SANDBOX/build/lib/mule/generated.py"

  run sh -c "cd '$SANDBOX' && sh tools/gen-decision-index.sh --check"
  [ "$status" -eq 0 ]
}

@test "gen-decision-index includes decision citations from conf files" {
  make_sandbox
  generated="$SANDBOX/decision-index-conf-test.md"

  run sh -c "cd '$SANDBOX' && sh tools/gen-decision-index.sh --out '$generated'"
  [ "$status" -eq 0 ]
  row=$(grep '| `FML-ADR-079` |' "$generated")
  [[ "$row" == *'`os/image/mkosi.conf`'* ]]
}

@test "gen-traceability is stable across locales" {
  if ! locale -a 2>/dev/null | grep -qi '^en_US\.utf8$'; then
    skip "en_US.UTF-8 not available on this machine"
  fi
  LC_ALL=en_US.UTF-8 run sh "$REPO/tools/gen-traceability.sh" --check
  [ "$status" -eq 0 ]
}

@test "gen-status --check detects a hand-edited STATUS.md" {
  make_sandbox
  # STATUS.md is generated and never hand-edited. A stale status page is how a
  # repository signals abandonment.
  printf '\nHand-edited line that generation would not produce.\n' \
    >> "$SANDBOX/STATUS.md"

  run sh -c "cd '$SANDBOX' && sh tools/gen-status.sh --check"
  [ "$status" -ne 0 ]
}

@test "gen-status reports an unowned critical-path trade as a risk" {
  make_sandbox

  # PLANTED, not observed. An earlier version of this test scanned the working
  # tree for critical-path trades with a TBD owner and asserted at least one
  # existed, so that the check could not pass vacuously. That was right while
  # every trade was unowned, and on 2026-08-31 every trade was assigned a named
  # owner and the test failed -- not because the generator regressed, but
  # because the condition it depended on had been fixed. A test that breaks
  # when the repository improves is testing the repository, not the generator.
  #
  # So the condition is created here and removed with the sandbox.
  target=""
  for f in "$SANDBOX"/docs/trades/TBR-*.md; do
    [ -e "$f" ] || continue
    case "$(basename "$f")" in _*) continue ;; esac
    grep -q "^critical-path: true" "$f" || continue
    target="$f"
    break
  done
  # If nothing is on the critical path at all, this test has nothing to say and
  # should fail loudly rather than pass quietly.
  [ -n "$target" ]

  sed -i 's/^owner: .*/owner: TBD-SRR/' "$target"
  id=$(sed -n 's/^id: *//p' "$target" | head -1)

  run sh -c "cd '$SANDBOX' && sh tools/gen-status.sh"
  [ "$status" -eq 0 ]

  # Whatever the wording, the risk section must name the trade.
  grep -q "$id" "$SANDBOX/STATUS.md"

  # And the count must have noticed it, so the check cannot pass on the trade
  # merely being listed somewhere in the register table.
  grep -qE '[1-9][0-9]* have no named owner' "$SANDBOX/STATUS.md"
}

@test "gen-status drops a closed trade from a decision's open-dependency column" {
  make_sandbox

  # PLANTED, not observed. The decisions table column is headed "Open trades it
  # depends on", and until trades started closing every dependency was open, so
  # nothing exercised the filter. A decision and its dependency are created here
  # so the test does not rely on the repository keeping an open dependency as it
  # closes trades.
  cat >"$SANDBOX/docs/trades/TBR-ZZZ-99-planted-dependency.md" <<'TRADE'
---
id: TBR-ZZZ-99
title: Planted open dependency
status: OPEN
owner: Test
area: ZZZ
priority: 99
function-owner: Test
critical-path: false
depends-on: []
feeds: []
requires-hardware: no
evidence: docs/evidence/TBR-ZZZ-99/
adr: []
target-date: TBD
---
# TBR-ZZZ-99 Planted open dependency
TRADE

  cat >"$SANDBOX/docs/adr/FML-ADR-901-planted-decision.md" <<'ADR'
---
id: FML-ADR-901
title: Planted decision depending on a trade
status: SELECTED
date: 2026-09-04
supersedes: none
superseded-by: none
trades: [TBR-ZZZ-99]
verification: TBD
---
# FML-ADR-901 Planted decision depending on a trade
ADR

  # While the dependency is open, the decision's row lists it.
  run sh -c "cd '$SANDBOX' && sh tools/gen-status.sh"
  [ "$status" -eq 0 ]
  grep -qE '`FML-ADR-901`.*TBR-ZZZ-99' "$SANDBOX/STATUS.md"

  # Close the dependency: the decision must stay, but must no longer list it as
  # an open dependency.
  sed -i 's/^status: OPEN/status: CLOSED/' \
    "$SANDBOX/docs/trades/TBR-ZZZ-99-planted-dependency.md"
  run sh -c "cd '$SANDBOX' && sh tools/gen-status.sh"
  [ "$status" -eq 0 ]
  grep -q '`FML-ADR-901`' "$SANDBOX/STATUS.md"
  ! grep -qE '`FML-ADR-901`.*TBR-ZZZ-99' "$SANDBOX/STATUS.md"
}

@test "gen-traceability --check fails on a binding requirement with no stage" {
  make_sandbox
  # A requirement with no validating stage is a defect, not a gap.
  cat > "$SANDBOX/docs/verification/planted-requirement.md" <<'REQ'
---
requirements:
  - id: FML-REQ-900
    source: CONOPS 0.0
    modal: shall
    text: Planted requirement with an allocation but no validating stage.
    allocation: FML-ADR-042
---

# Planted requirement
REQ

  run sh -c "cd '$SANDBOX' && sh tools/gen-traceability.sh --check"
  [ "$status" -ne 0 ]
}

@test "gen-traceability --check accepts a fully traced binding requirement" {
  make_sandbox
  cat > "$SANDBOX/docs/verification/planted-requirement.md" <<'REQ'
---
requirements:
  - id: FML-REQ-901
    source: CONOPS 0.0
    modal: shall
    text: Planted requirement with both an allocation and a validating stage.
    allocation: FML-ADR-042
    stage: STAGE-0
---

# Planted requirement
REQ

  run sh -c "cd '$SANDBOX' && sh tools/gen-traceability.sh --check"
  [ "$status" -eq 0 ]
}

# --- identifier allocation --------------------------------------------------

@test "new-adr allocates the next unused identifier and never reuses one" {
  make_sandbox
  # Derived, not hardcoded: the register grows, and a hardcoded number would
  # make this test fail for the wrong reason every time an ADR is added.
  highest=$(ls "$SANDBOX/docs/adr" | sed -n 's/^FML-ADR-\([0-9][0-9][0-9]\)-.*/\1/p' |
    sort -n | tail -1)
  expected=$(printf 'FML-ADR-%03d' "$((10#$highest + 1))")

  run sh -c "cd '$SANDBOX' && sh tools/new-adr.sh 'Planted test decision'"
  [ "$status" -eq 0 ]
  [ -f "$SANDBOX/docs/adr/$expected-planted-test-decision.md" ]
}

@test "new-trade allocates within its area and creates the evidence directory" {
  make_sandbox
  highest=$(ls "$SANDBOX/docs/trades" | sed -n 's/^TBR-RF-\([0-9][0-9]\)-.*/\1/p' |
    sort -n | tail -1)
  expected=$(printf 'TBR-RF-%02d' "$((10#$highest + 1))")

  run sh -c "cd '$SANDBOX' && sh tools/new-trade.sh RF 'Planted test question'"
  [ "$status" -eq 0 ]
  [ -f "$SANDBOX/docs/trades/$expected-planted-test-question.md" ]
  # The evidence directory exists before the work does, so that the closure
  # gate is written before the evidence is gathered.
  [ -d "$SANDBOX/docs/evidence/$expected" ]
  [ -f "$SANDBOX/docs/evidence/$expected/README.md" ]
}

@test "a generated ADR passes validation unmodified" {
  make_sandbox
  sh -c "cd '$SANDBOX' && sh tools/new-adr.sh 'Planted test decision'"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -eq 0 ]
}

@test "a generated trade is invalid until it has an ITEP campaign" {
  make_sandbox
  sh -c "cd '$SANDBOX' && sh tools/new-trade.sh RF 'Planted test question'"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"

  # This is correct behaviour, not a generator defect: check 10 requires every
  # open trade to have a campaign, and a trade nobody has planned to close is
  # a trade that will not close. An earlier version of this test asserted the
  # generated trade passed, which check 10 had made impossible.
  [ "$status" -ne 0 ]

  # The campaign gap must be the ONLY thing wrong, otherwise the generator is
  # producing incomplete artifacts and this test would hide it.
  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1 | grep -c '^FAIL'"
  [ "$output" -eq 1 ]
  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1 | grep '^FAIL'"
  [[ "$output" == *"does not appear in"* ]]
}

@test "new-adr refuses to overwrite an existing file" {
  make_sandbox
  sh -c "cd '$SANDBOX' && sh tools/new-adr.sh 'Planted test decision'"
  # Confirm the second call does not clobber the first.
  run sh -c "cd '$SANDBOX' && sh tools/new-adr.sh 'Planted test decision'"
  [ "$status" -eq 0 ]
  # The second call allocates the NEXT identifier rather than overwriting the
  # first. Identifiers are permanent and never reused.
  count=$(ls "$SANDBOX/docs/adr" | grep -c -- '-planted-test-decision\.md$')
  [ "$count" -eq 2 ]
}

@test "validate-docs catches a mesh-building script that omits bridge_loop_avoidance" {
  make_sandbox
  # The exact regression: test/bench/80211s-mesh.sh shipped without this line
  # from the day it was written, so every run of it built a mesh with bridge
  # loop avoidance ENABLED, which is the opposite of FML-ADR-056. Removing the
  # line reproduces the tree as it stood before 2026-08-30.
  target="$SANDBOX/test/bench/80211s-mesh.sh"
  grep -q 'bridge_loop_avoidance 0' "$target"
  sed -i '/bridge_loop_avoidance 0/d' "$target"

  run sh "$SANDBOX/tools/validate-docs.sh" "$SANDBOX"
  [ "$status" -ne 0 ]

  # Assert on the MESSAGE, not only on the exit status. A crashing script also
  # exits non-zero, and an earlier test in this file passed for years against a
  # check that was crashing rather than failing. The named script must appear
  # too, or the check fired for some unrelated reason.
  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [[ "$output" == *"without setting bridge_loop_avoidance"* ]]
  [[ "$output" == *"80211s-mesh.sh"* ]]
}

@test "validate-docs catches a probe sourcing toolchain pins without triggering on them" {
  make_sandbox
  # GAP-07: lora-probe.yml sources tools/toolchain-versions.sh for the pinned
  # meshtasticd image, so a pin bump must re-run it. Removing the pin file from
  # the trigger paths (while leaving the source line) reproduces the gap: the
  # probe still reads the pins but no longer re-runs when they change.
  target="$SANDBOX/.github/workflows/lora-probe.yml"
  grep -qF '. tools/toolchain-versions.sh' "$target"
  # Both push and pull_request list the pin, with different YAML quoting.
  sed -Ei '/^[[:space:]]*-[[:space:]]*"?tools\/toolchain-versions\.sh"?[[:space:]]*$/d' "$target"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -ne 0 ]
  [[ "$output" == *"does not list it in its trigger paths"* ]]
  [[ "$output" == *"lora-probe.yml"* ]]
}

@test "validate-docs catches the trades page stating a closed trade as open" {
  make_sandbox
  # GAP-08: docs/trades/README.md is hand-maintained, so its status table drifts
  # from the authoritative trade records when a trade closes. Flip a CLOSED
  # trade's table cell back to OPEN and the check must fire.
  target="$SANDBOX/docs/trades/README.md"
  grep -q '`TBR-TAK-01`' "$target"
  sed -i "/\`TBR-TAK-01\`/ s/\`CLOSED\`/\`OPEN\`/" "$target"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -ne 0 ]
  [[ "$output" == *"contradicts a trade record"* || "$output" == *"but its record is"* ]]
  [[ "$output" == *"TBR-TAK-01"* ]]
}

@test "validate-docs catches a signal figure published without its configuration" {
  make_sandbox
  # The 2026-10-02 defect: the three-node observation record published RSSI and
  # SNR while the same file said the antenna, orientation and separation were
  # "Not recorded" and the ambient conditions "Not measured". Put the figures
  # back and the check must fire. A token check for the word "antenna" would
  # NOT catch this, because the broken file contained it inside the disclaimer.
  target="$SANDBOX/docs/evidence/TBR-NET-02/2026-10-02-three-node-lab-observations.json"
  grep -q '"antenna_model_orientation_separation": "Not recorded"' "$target"
  sed -i 's/"mqtt_on_observed_rf_packets": false,/"mqtt_on_observed_rf_packets": false,\n    "outward_rssi_dbm": -18,\n    "outward_snr_db": 10.75,/' "$target"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -ne 0 ]
  [[ "$output" == *"publishes a received-signal figure and disclaims the configuration"* ]]
  [[ "$output" == *"2026-10-02-three-node-lab-observations.json"* ]]
}

@test "validate-docs allows a signal figure whose configuration is recorded" {
  make_sandbox
  # The other half, and the one that keeps the check honest: the September radio
  # record publishes RSSI and SNR and states the antenna, separation,
  # orientation and ambient conditions, so it must pass. Remove only the antenna
  # and the same figures must then fail, which proves the check sees them rather
  # than passing the file because it never found a figure at all.
  target="$SANDBOX/docs/evidence/TBR-NET-02/2026-09-27-one-lora-hop-to-a-partner-node.md"
  grep -q 'RSSI approx' "$target"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -eq 0 ]

  sed -i 's/\*\*stock antenna\*\*, vertical\./antenna model not recorded./' "$target"
  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -ne 0 ]
  [[ "$output" == *"one-lora-hop-to-a-partner-node.md"* ]]
}

@test "validate-docs catches iw's signal: spelling, not only rssi and snr" {
  make_sandbox
  # Found on the bench, 2026-10-03. The check was written against the
  # Meshtastic record, which prints rssi= and snr=, so its pattern looked for
  # those two words only. `iw station dump` -- the reader every Wi-Fi bearer
  # bring-up uses -- prints neither: a real capture taken with a phone
  # associated to the bench AP carried four figures, all spelled
  # "signal:  -58 dBm", "signal avg:", "beacon signal avg:", and the check was
  # blind to every one. A capture filed as evidence would have published RF
  # figures with no recorded geometry and passed CI, which is the 2026-10-02
  # defect in a shape the check could not see.
  target="$SANDBOX/docs/evidence/TBR-NET-02/2026-10-02-three-node-lab-observations.json"
  grep -q '"antenna_model_orientation_separation": "Not recorded"' "$target"
  sed -i 's/"mqtt_on_observed_rf_packets": false,/"mqtt_on_observed_rf_packets": false,\n    "iw_station_dump": "signal:  -58 dBm",/' "$target"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -ne 0 ]
  [[ "$output" == *"publishes a received-signal figure and disclaims the configuration"* ]]
  [[ "$output" == *"2026-10-02-three-node-lab-observations.json"* ]]
}


@test "validate-docs catches an artifact asserting HARDWARE-VERIFIED as its status" {
  make_sandbox
  # Check 13 used to step aside the moment any evidence file existed, which it
  # had done for weeks while AGENTS.md still advertised it as machine-checked.
  # It now guards the claim instead. Assert the tier on a real artifact and it
  # must fire.
  target="$SANDBOX/docs/evidence/TBR-NET-02/2026-10-02-three-node-lab-boundaries.md"
  grep -q "Real-hardware lab observations" "$target"
  sed -i '1a\
\
**Tier:** `HARDWARE-VERIFIED`' "$target"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -ne 0 ]
  [[ "$output" == *"asserts HARDWARE-VERIFIED as its status"* ]]
}

@test "validate-docs allows a status line that names HARDWARE-VERIFIED without claiming it" {
  make_sandbox
  # The discriminator is "begins with", not "contains". The September radio
  # record reads "**Tier: deferred (... formal HARDWARE-VERIFIED held).**" -- a
  # status line carrying the word while correctly refusing the tier. A contains
  # test would fire on the most carefully worded artifact in the repository and
  # teach someone to delete the honest sentence.
  target="$SANDBOX/docs/evidence/TBR-NET-02/2026-09-27-one-lora-hop-to-a-partner-node.md"
  grep -q "formal \`HARDWARE-VERIFIED\` held" "$target"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -eq 0 ]
}

@test "validate-docs catches an equipment identifier in committed evidence" {
  make_sandbox
  # SECURITY.md forbids publishing what identifiers a deployment's equipment
  # carries, and gitleaks does not look for MAC addresses. A universally
  # administered OUI names a real part; plant one and the build must stop.
  printf 'Station dc:a6:32:de:ad:be signal -40 dBm\n' \
    >>"$SANDBOX/docs/evidence/TBR-NET-05/README.md"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -ne 0 ]
  [[ "$output" == *"equipment MAC"* ]]
}

@test "validate-docs allows the virtual addresses most of the evidence base carries" {
  make_sandbox
  # 45 locally administered MACs are already committed under docs/evidence/ --
  # what mac80211_hwsim and veth invent. They identify nothing, and failing on
  # them would mean scrubbing meaningless values everywhere, which is how a
  # check gets ignored.
  printf 'orig 1e:fa:23:ea:fb:69 via ff:ff:ff:ff:ff:ff\ninet6 fe80::4c59:ecff:fee3:6716/64\n' \
    >>"$SANDBOX/docs/evidence/TBR-NET-05/README.md"

  run sh -c "sh '$SANDBOX/tools/validate-docs.sh' '$SANDBOX' 2>&1"
  [ "$status" -eq 0 ]
}
