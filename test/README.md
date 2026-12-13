# Test

## What CI actually verifies

**CI has no radios, no battery, and no enclosure.**

A green pipeline means:

- The files parse.
- The linters are satisfied.
- The fakes pass.
- The documents are internally consistent: identifiers are unique, cited trades
  exist, the remediation findings register and closure packets agree with the
  plan, `STATUS.md` is not stale, and no image reference uses a mutable tag.
- On changes to its inputs, the development image passes the `FML-ADR-081`
  sequence (`image.yml`): two clean networked builds and one network-isolated
  build produce identical raw images, and the result boots to
  `multi-user.target` under QEMU with no guest network. Reproducible between
  builds on one runner, not shown across hosts.

**It says nothing about whether the system works on hardware.** Not whether a
radio enumerates, whether a mesh forms, whether the node survives a day on
battery, or whether it stays cool in an enclosure.

It does say something about whether the **software** is correct and whether the
part of the user flow the node actually implements is coherent, because
`test/digital_twin/` exercises that end to end. That result is worth having and it
has its own word.

It does **not** cover the whole of the CONOPS section 82 flow. Authentication,
authorization and operating a service are absent from the node, and
`test/digital_twin/README.md` names each gap and the trade blocking it. A green
pipeline is not evidence about any of them.

This is worth stating plainly because a green badge on a repository is read as
evidence of function, and here it is not. That is also why this repository
carries no badges. See `AGENTS.md`.

Hardware-in-the-loop verification belongs to the **qualification stages**, and
to nothing else. The first hardware gate that exists today is the promotion
gate in `os/release/README.md`.

## Layout

| Directory | Contents |
| --- | --- |
| `unit/` | Unit tests. `bats` for shell, `pytest` for Python. Run in CI. |
| `digital_twin/` | The software digital twin: the real node logic end to end, hardware replaced by fakes. Carries `mutations.yml`, the list of defects the suite must detect. |
| `fixtures/` | Recorded output captured from real hardware, replayed against fakes. |
| `stages/` | Qualification stage definitions. One directory per stage. |
| `bench/` | Bench procedures and instrumentation notes. |
| `ftx-2027-iec/` | Experimental (FTX 2027): the laboratory start-up and end to end smoke test of an FTX node. |
| `results/` | Measured data from stage execution. Structured, currently empty. |

## Can these tests fail?

A passing suite proves the tests agree with the code. It does not prove they
would notice if the code were wrong, and those are different claims. Line
coverage does not close the gap: this suite once ran at 96% line coverage on the
node while failing to notice that battery, network, LoRa and thermal state could
all be hardcoded to a healthy answer.

`tools/mutation-check.py` checks the second claim directly. It breaks the node
one specific way at a time and requires the suite to fail each time. It runs in
CI alongside the linters, and `test/digital_twin/mutations.yml` is the list of things
the suite is required to be able to detect.

**Whenever a check is added, confirm it can fail.** A regulatory or safety check
nobody has ever seen fire is indistinguishable from one that cannot fire, and
this repository has already shipped one of those: an EIRP comparison that
checked a resolved value against the profile field it had just been copied from.

Trade evidence is **not** here. It lives in `docs/evidence/<TRADE-ID>/`. A
trade closes a question during design; a stage validates a requirement against
a build. Where the same measurement serves both, one cites the other rather
than being copied.

## The three evidence tiers

All testing is hypothetical until someone brings hardware to the loop. That is a
statement about what the evidence supports, not permission to write untested
code.

| Status | What the claim rests on | Supports a claim about |
| --- | --- | --- |
| `UNVERIFIED` | nothing exercised | nothing |
| `SIMULATED` | fakes or recorded fixtures | software logic, integration, user flow |
| `HARDWARE-VERIFIED` | the real hardware that claim is about | physical behaviour |

**Nothing in this repository is `HARDWARE-VERIFIED`.** Physical lab nodes now
exist -- the "no node exists" reason this sentence used to give is out of date --
and the [three-node observations][lab] record measured radio/API carriage and
service recovery with explicit intervention boundaries. They are trade evidence,
not a qualification-stage result, and no evidence-tier promotion follows from
them; `test/results/` remains empty. The private assisted bridge is not runnable
from a fresh checkout, and CI does not establish its physical results or
unattended operation.

[lab]: ../docs/evidence/TBR-NET-02/2026-10-02-three-node-lab-boundaries.md

`SIMULATED` never supports a claim about RF, power, thermal, timing under load,
or driver behaviour. Those are `UNVERIFIED` regardless of how green the suite
is, and `docs/evidence/README.md` says the same thing about evidence produced
against a fake.

## Running the tests

```sh
tools/lint.sh          # linters and repository checks
pytest                 # Python unit tests and software digital twin scenarios
bats test/unit         # shell unit tests
```

`tools/lint.sh` skips any linter that is not installed and says which. CI
installs all of them.

## Fakes and fixtures

Two or three physical nodes will exist for a long time, and **contributors will
have none**. The hardware abstraction rule in `AGENTS.md` and
`services/README.md` follows from that:

- Every function that reads or controls radio, power, thermal, or time state
  **shall** sit behind a narrow interface with a fake or recorded-fixture
  implementation.
- Service-plane and status code **shall** run and be testable on an ordinary
  laptop against fakes, with no radios present.

**Fixtures** in `test/fixtures/` are recorded output captured from real
hardware: `dmesg`, `iw`, `batctl`, power and thermal readings. Each is stored
with the **node identifier, capture date, and image build** recorded alongside
it. A fixture with no provenance is not a fixture; it is a file someone
remembers making.

Scrub before committing. A captured log can contain a credential, an
identifier, or a location. See `SECURITY.md`.

**A test that passes against a fake proves the code handles that recorded
input.** It does not prove the hardware behaves that way, and it never proves a
physical property. Evidence produced against a fake never supports a claim
about physical behaviour.

## What is tested today

| Subject | How |
| --- | --- |
| Documentation consistency | `tools/validate-docs.sh` |
| Remediation findings and closure packets | `tools/validate-findings.py`, and `test/unit/` |
| Prior-art inventory and reuse gates | `tools/validate-prior-art.py`, and `test/unit/` |
| `STATUS.md` freshness | `tools/gen-status.sh --check` |
| Requirement traceability | `tools/gen-traceability.sh --check` |
| Mission package schema and repository rules | `tools/validate-mission.py`, and `test/unit/` |
| Shell tooling | `bats`, in `test/unit/` |
| Configuration resolution and region validation | `mule/configuration.py`, `python -m mule`, and `test/unit/` |
| End-to-end node flow and fail-closed behaviour | `test/digital_twin/` |
| Ansible playbook syntax | `ansible-playbook --check` |
| Secrets | `gitleaks` |

The node's decision logic lives in `mule/` and is exercised by the software digital twin
here. There is no *service* application code: per `AGENTS.md`, build system
before application code, and the four placeholder services must not be
implemented until their blocking trades close.
