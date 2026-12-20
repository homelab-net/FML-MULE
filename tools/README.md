# Tools

Repository scripts for documentation validation, identifier allocation, and
generation.

Most tools are POSIX `sh`. The mission and configuration tools are Python and
use the pinned dependencies installed by `install-deps.sh`; JSON Schema
validation is shared with the runtime code in `mule/mission.py`.

`install-deps.sh` is the one exception, and is not a validation script: it
installs the toolchain the others are checked by, so it needs `apt-get`,
`curl`, network access, and the ability to become root.

## Scripts

| Script | Purpose |
| --- | --- |
| `install-deps.sh` | Install the toolchain `lint.sh` runs. `--check` reports what is missing without installing. |
| `requirements-dev.txt` | The pinned Python toolchain. Generated, never hand-edited. `FML-ADR-058`. |
| `toolchain-versions.sh` | Pinned versions and digests of the non-apt, non-Python tools. Sourced, never executed. |
| `check-toolchain-arm64.sh` | Check the pinned toolchain could install on arm64. Needs network; not run by `lint.sh`. |
| `requirements-lora.txt` | The pinned Meshtastic client for LoRa plane work. Generated, never hand-edited. |
| `lint.sh` | Run every configured linter. Skips what is not installed. |
| `validate-docs.sh` | Validate decision records, findings, closure packets, the fork ledger, and image references. |
| `validate-findings.py` | Validate the remediation register and evidence-backed finding closure. |
| `validate-identifiers.py` | Refuse committed evidence that carries an equipment identifier. Universally administered MACs and the IPv6 link-locals that encode them; hwsim/veth addresses identify nothing and are allowed. |
| `scrub-telemetry.py` | Redact those identifiers from a `capture-telemetry.py` document and record what was removed. Run it before filing a capture. |
| `validate-prior-art.py` | Validate the OSS candidate corpus, immutable references, evaluation links, licenses, and adoption approvals. |
| `new-adr.sh` | Allocate the next unused ADR identifier and create the file. |
| `new-trade.sh` | Allocate the next unused trade identifier and create the file. |
| `gen-status.sh` | Generate `STATUS.md`. Never hand-edit that file. |
| `gen-traceability.sh` | Generate the requirement traceability matrix. |
| `validate-mission.py` | Validate mission packages against the schema and the repository rules. |
| `ftx-mbtiles.py` | Experimental (FTX 2027): build a raster MBTiles from a public-domain or licensed tile source, size one, or check one against what ATAK reads. |
| `ftx-map-places.py` | Experimental (FTX 2027): list the places that matter in an area (hospitals, towns, helipads) from an OpenStreetMap file on this computer, for `ftx-map-plan.py`. |
| `ftx-map-plan.py` | Experimental (FTX 2027): choose which squares of the area get satellite zooms 17 to 19, most important first, within a size limit. |
| `ftx-map-photos.py` | Experimental (FTX 2027): cut NAIP aerial photos into the zoom 17 to 19 tiles the plan chose, adding them to the file `ftx-mbtiles.py` made, and stop before the size limit. |

## Before opening a pull request

```sh
tools/install-deps.sh   # once per machine
tools/lint.sh
```

That runs the linters and the repository checks together. **Read the exit code,
not the last line**: `lint.sh` skips every tool it cannot find and still prints
a cheerful summary, so on a machine without the toolchain a green-looking run
has checked almost nothing.

`install-deps.sh` closes that gap. Run `tools/install-deps.sh --check` to see
what is missing without installing anything.

## `install-deps.sh`

```sh
tools/install-deps.sh [--check]
```

Installs `shellcheck`, `bats` and Node from apt; `shfmt` and `gitleaks` from
their release pages, pinned by version and verified by SHA-256;
`markdownlint-cli2` globally with npm at a pinned version; and the Python
toolchain into a virtualenv at `.venv`, at the exact versions recorded in
`tools/requirements-dev.txt`.

The split is deliberate. A tool comes from apt where the distribution build is
what we want and its version does not decide what passes. It is pinned from
upstream where the version **does** decide what passes: a linter release adds
rules, and a tree that passed yesterday fails today with no commit in between.

`gitleaks` moved off apt for a second reason. Debian's build answers `version
is set by build process` when asked, so neither a contributor nor CI could say
which scanner had run, and the packaged version differs between Debian and
Ubuntu. That is the wrong property for a secret scanner.

The virtualenv exists because Debian marks its system Python externally
managed, and because one project's linters have no business being installed
system-wide. `lint.sh` puts `.venv/bin` on its `PATH` when the directory is
there, so running the installer is enough; you do not have to activate it
first. To run those tools by hand, `. .venv/bin/activate`.

It installs only the tools that check this repository, not `batctl`, `iw`,
`tcpdump` or `iputils-arping`, which the network plane work needs; see
`docs/dev-machine.md`.

`--only` installs a subset: `apt`, `python`, `shfmt`, `gitleaks`, `node`,
`lora`, comma-separated.
It exists so `.github/workflows/lint.yml` can call this script per job instead
of restating the package list, which is why there is now one source of
toolchain versions rather than two. A contributor does not normally need it.

**This script is the authoritative list.** Add a tool here and CI picks it up
with no second edit. That is the reverse of how it started, when the workflow
carried the list and this script mirrored it.

## `requirements-dev.txt`

The pinned Python toolchain (`FML-ADR-058`). **Generated, never hand-edited.**

It records the fully resolved set, all thirty-six packages rather than the
eight direct ones, so that `tools/lint.sh` passing identifies which linters
passed. Pinning only the direct dependencies would reproduce the same drift one
layer down.

The file's header carries the refresh procedure. The rule it exists to enforce:
run `tools/lint.sh` and see it pass **before** capturing the set, because a set
that has not been exercised is a guess with version numbers on it. Editing a
version by hand produces exactly that.

Refreshing it is an ordinary change, reviewed like any other, consistent with
the dependency policy in `CONTRIBUTING.md`. What the pin does **not** give you
is artifact integrity: `==` fixes the version, not the file behind it, which is
weaker than the digest pinning this repository requires of container images.
`FML-ADR-058` records that inconsistency rather than leaving it to be
discovered.

### The LoRa plane bench

```sh
tools/install-deps.sh --only lora
```

Not installed by default, because most work in this repository does not touch
the LoRa plane and the group pulls a container runtime and an image. That
sentence was here before it was true: the script defaulted to every group, so a
fresh Debian install ended up with `docker.io` and `criu` in order to run a
linter. `.github/workflows/lint.yml` now installs the toolchain on a pristine
`debian:13` on every run, which is what would have caught it.

It installs `docker.io`, the `meshtasticd` image **by immutable digest** from
`tools/toolchain-versions.sh`, and the Meshtastic client pinned in
`tools/requirements-lora.txt` into `.venv-lora`.

The client is in its own virtualenv, not `.venv`. That file is the toolchain
`tools/lint.sh` runs and CI installs it in three jobs; no linter needs a
Meshtastic client, and keeping them apart means neither can break the other's
resolution.

`.github/workflows/lora-probe.yml` reads the same image digest from the same
file, so the probe and a bench run the same daemon build.

Once installed, two nodes in simulation or a physical device on USB serial:

```sh
.venv-lora/bin/meshtastic --port /dev/ttyACM0 --info
```

### arm64

Everything here was resolved on `x86_64`, and the compute element is expected
to be an `arm64` board. `tools/check-toolchain-arm64.sh` asks whether that
would work, on every CI run:

```sh
tools/check-toolchain-arm64.sh
```

It checks that every pinned package has an `aarch64` wheel, refusing a source
fallback so a missing wheel fails here rather than becoming a compiler on
somebody's board, and that the pinned `arm64` binaries are published at the
digests `toolchain-versions.sh` records.

**It proves resolvability, not function.** Nothing in this repository executes
an `arm64` binary. A green run means the install would find its files; it says
nothing about whether the tools work there, and nothing whatever about the
node. It needs network, which is why `tools/lint.sh` does not run it: `lint.sh`
is offline and should stay that way.

### CI installs from this file too

`.github/workflows/lint.yml` calls `tools/install-deps.sh --only python`, so
continuous integration resolves nothing of its own and installs the same set a
contributor does. CI also pins its interpreter to Python 3.13, the version this
file was resolved against and the one Debian stable ships (`FML-ADR-022`).

A disagreement between a local run and a CI run is therefore a real
disagreement, which is the property the pin exists to provide.

## `validate-docs.sh`

```sh
tools/validate-docs.sh
```

Checks:

1. Every ADR has the eight required sections.
2. Every ADR has its frontmatter fields, with a status from the vocabulary.
3. No ADR identifier is duplicated, and each matches its filename.
4. Every trade an ADR cites exists in `docs/trades/`.
5. Every trade has the six required sections and its frontmatter fields.
6. No trade identifier is duplicated, and each matches its filename.
7. Every trade's evidence directory exists, and a `CLOSED` trade's directory
   holds actual evidence. **A trade does not close on wording alone.**
   An evidence README cannot claim `**Current contents:** none.` while
   artifacts exist, including in child directories. Other prose still needs
   review.
8. **Every patch file in `os/kernel/patches/` has an entry in `docs/forks/`.**
   Every carried patch is a liability with a name attached, and the failure
   this catches is otherwise silent: a patch lands, works, and is forgotten
   until the day it does not apply.
9. **No OCI image reference anywhere uses a mutable tag.** Matched on reference
   shape rather than on a keyword, so a tag cannot slip in through a syntax the
   check did not anticipate. Documentation counter-examples under
   `example.org` and `example.invalid` are exempt, narrowly and deliberately:
   those hostnames cannot resolve to a real registry.
10. Every approved prior-art candidate appears exactly once. Evaluated
    artifacts use immutable references, evaluation documents resolve, and an
    architecture-changing reuse mode has a named owner approval.
11. Every remediation-plan finding appears exactly once in the findings
    register, with matching parent metadata and an acyclic dependency graph.
12. Every finding evidence link resolves inside that finding's evidence
    directory. A `CLOSED` finding has a schema-valid closure packet, checked
    artifact hashes, and the required independent reviewer separation.

The prior-art check is implemented by `validate-prior-art.py`:

```sh
tools/validate-prior-art.py
```

The last two findings checks are implemented by `validate-findings.py`. Run it
directly for concise findings diagnostics:

```sh
tools/validate-findings.py
```

It requires Python, PyYAML, and `jsonschema`. It validates the committed plan,
`docs/findings/register.yml`, and closure packet frontmatter under
`docs/evidence/findings/<FINDING-ID>/`. It also resolves implementation commits
when the repository's Git metadata is available.

## `new-adr.sh` and `new-trade.sh`

```sh
tools/new-adr.sh "Short decision title in sentence case"
tools/new-trade.sh RF "Short question in sentence case"
```

**Identifiers are permanent and never reused.** These scripts take the highest
identifier ever recorded, from the working tree **and from the full git
history**, and add one. They do not count files and they do not fill gaps: a
gap in the numbering is information, and filling it destroys that information.

`new-trade.sh` also creates the trade's evidence directory, so that the closure
gate is written before evidence is gathered and the result cannot be graded
against a standard invented after seeing it.

One limitation, stated rather than hidden: the history check reads committed
files. An identifier allocated and then deleted **before being committed** can
be reissued. In the normal workflow, where a new record is committed on the
branch that introduces it, this does not arise.

## `gen-status.sh`

```sh
tools/gen-status.sh            # write STATUS.md
tools/gen-status.sh --check    # fail if the committed copy is stale
```

**`STATUS.md` is generated and never hand-edited.** A stale status page is how
a repository signals abandonment, so CI runs `--check` and fails the build if
the committed copy differs from freshly generated output.

Reads ADR and trade frontmatter and the roles table in `MAINTAINERS.md`, and
reports decisions by status, open trades with owners, the critical path, and
vacant maintainer roles. A critical-path trade with owner `TBD` is reported as
a program risk, because it is one.

## `gen-traceability.sh`

```sh
tools/gen-traceability.sh            # write docs/verification/traceability.md
tools/gen-traceability.sh --check    # fail on any untraced binding requirement
```

**Traceability is a build artifact, not a document someone maintains.**

Reads requirement frontmatter from documents under `docs/` and produces the
matrix. `--check` **fails the build** when any `shall` requirement lacks either
an architecture allocation or a validating stage.

The requirement set is not yet populated, because the CONOPS has not been
transcribed. The generator and its check are wired up regardless, so that the
first requirement to land arrives into working machinery. Hand-extracted
traceability has already failed once in this program's history.

## `validate-mission.py`

```sh
tools/validate-mission.py                       # every example
tools/validate-mission.py path/to/package.json  # a specific package
```

Two layers, deliberately kept apart:

- **Schema**, from `mission/schema/`. Describes packages generally, including
  real ones.
- **Repository rules.** Constraints on packages *committed here*, chiefly the
  publication rule: nothing under `mission/examples/` may be a real
  configuration.

A schema that forbade real packages outright could not validate the packages
the system actually runs, which is why the two are separate.

Files named `valid-*.json` are expected to pass and `invalid-*.json` to fail,
and that expectation is itself checked. A counter-example that stops being
caught is a regression, not a test that quietly started passing.

Requires the runtime `jsonschema` dependency pinned in `pyproject.toml` and the
development lock. A missing dependency prevents the validator from starting;
schema validation is never skipped.

## Writing a new tool

- POSIX `sh` where possible, `bash` where not.
- Open with `set -eu` and a usage comment.
- `shellcheck` clean, `shfmt -i 2 -ci` formatted.
- No dependency a contributor would have to install to run the repository's
  basic checks.
- A `--check` mode for anything that generates a file, so CI can verify the
  committed copy without writing to the tree.
