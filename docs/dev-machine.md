# Working on a development machine

## Who this is for

You have this repository checked out on a real machine rather than in hosted
CI. Read this before you start work, then `AGENTS.md`, then `STATUS.md`, then
`docs/ROADMAP-DEV.md` for what to build.

Early work in this repository used hosted CI and containers. The
[three-node lab record][lab] now adds physical radio and service-recovery
observations, with explicit intervention and fresh-checkout limits. This file
describes a development machine's capabilities; attached hardware and local
configuration determine which experiments it can actually run.

[lab]: evidence/TBR-NET-02/2026-10-02-three-node-lab-boundaries.md

## The first thing, because it is the thing that will fool you

`tools/lint.sh` **skips every tool that is not installed** and then prints:

```text
All linters that ran are clean.
```

Read the wording. On a fresh machine that message appears after running almost
nothing, and the exit code is zero.

So: install the toolchain until `tools/lint.sh` reports nothing skipped.

```sh
tools/install-deps.sh
```

`tools/install-deps.sh` is the authoritative list: `.github/workflows/lint.yml`
calls it rather than restating the packages (`FML-ADR-058`), so continuous
integration installs what you install. `tools/install-deps.sh --check` tells you
what is still missing without installing anything. Until nothing is skipped a
green run means nothing, and "a signal that looks like success" is this
repository's signature failure. It is waiting for you on line one.

## Rapid feedback on the FTX branch

The Lint workflow runs the pinned Ruff lint and format checks and the seven
FTX smoke, isolation, workload, collector, renderer, setup and replica unit
modules first. Python,
Shell and Fresh Debian install depend on this rapid gate; a failed gate
fails those checks explicitly rather than allowing a successful skip.
All three comprehensive jobs still execute for a passing gate. Secret,
document, Markdown, YAML and arm64 checks and the separate Topology
workflow remain independent. The additional Offline OTS UI build job
compiles the pinned upstream UI with the local map source overlay and
publishes a provisioning archive; it does not replace any existing gate.
Existing check names are unchanged.

Fresh Debian install now tries the official Debian 13 image on ECR Public
first and Docker Hub second, with a bounded pull attempt for each. Both
references use the exact immutable manifest digest observed in the passing
PR #254 fresh-install job (153764599872). A registry that cannot serve that
digest fails the pull; no mutable tag is substituted. The runner checks
out the full history and runs the original toolchain
installation and complete lint suite inside a fresh Debian 13 container.
Neither a registry failure nor a skipped tool is treated as success.
The alternate registry addresses the repeated pre-install registry errors
on PR #255; the new container invocation still requires hosted CI
verification. No production operating system or toolchain change.

For local iteration on the same FTX tests:

```sh
tools/install-deps.sh --only python
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q test/unit/test_ftx_lab_smoke.py \
  test/unit/test_ftx_offline_smoke.py \
  test/unit/test_ftx_client_workload.py test/unit/test_ftx_collect.py \
  test/unit/test_ftx_render.py test/unit/test_ftx_setup.py \
  test/unit/test_ftx_replica.py
```

This is rapid feedback, not a replacement for the full lint suite.
Successful-commit wall-clock time may increase by the gate duration;
measure it before adopting further scheduling changes. The gate reduces
wasted work on failed commits.

## What this machine can do that hosted CI cannot

**802.11s, which nothing in this repository had ever exercised.** A hosted
runner's kernel carries no wireless stack, so `mac80211_hwsim` cannot load and
the association layer `FML-ADR-053` selects has no coverage from CI. The mesh
probe forms its mesh over `veth`, which is not wireless at all.

```sh
sudo test/bench/80211s-mesh.sh
```

Two virtual radios, an 802.11s mesh, `batman-adv` over it, and traffic across.
`--line` gives three nodes where node 1 cannot hear node 3, so **multi-hop over
real 802.11s** without hardware and without `wmediumd`.
It also asserts the carrier gating `FML-ADR-059` depends on: a mesh point
reports carrier only once joined, which is what stops `networkd` attaching an
interface before `wpa_supplicant` has associated.

It proves nothing about RF. `hwsim` models the 802.11 MAC: no propagation, no
path loss, no interference, no rate adaptation, no antenna.

**A live EUD against a real service stack.** With a Wi-Fi adapter that does AP
mode you can run the whole service-plane flow -- an access point, OpenTAKServer
behind mutual TLS, and a real iTAK client enrolling and streaming CoT.
`docs/bench-service-bringup.md` records that bench, how it is made
reboot-persistent, and, most usefully, **every place its bring-up differs from
the CM4 field node** the BOM specifies -- the onboard AP radio, `arm64` images,
Quadlets, `networkd`, and the footprint questions this x86 bench cannot answer.

| Capability | Why CI cannot | Roadmap item |
| --- | --- | --- |
| 802.11s association, via `mac80211_hwsim` | GitHub hosted runners ship no wireless stack at all | 1.7 |
| Real systemd units and boot ordering | No init, no boot | 1.2 |
| Real `iw` and `batctl` against a live mesh | No wireless devices to read | 1.6 |
| Meshtastic on real interfaces rather than a Docker bridge | CI has no radio and no serial | 1.1 |
| The software digital twin, iterated in seconds | Nothing, this is convenience | all |

Item 1.7 is the one that matters. It is blocked in `docs/ROADMAP-DEV.md`
specifically on "a machine with a wireless stack", and you are that machine.

## What it still cannot do, and must not claim

- **It is not the target architecture.** `TBR-HW-01` is open and the target is
  likely ARM. A development mini PC is x86-64.
- **It exercises the portable half only.** `FML-ADR-040` and `os/README.md`
  split the system into a portable userland and a hardware-specific kernel and
  board support package. This machine says nothing about the second.
- **A software-only development machine has no physical radio evidence.**
  `mac80211_hwsim` exercises the 802.11 stack, not propagation or a radio.
  Attached LoRa radios and an SDR enabled the separate [lab observations][lab];
  those results do not establish HaLow, power or thermal performance.
- **Nothing done here earns `HARDWARE-VERIFIED`.** The tier stays `SIMULATED`.

"It ran on real Debian on real hardware" is a true sentence that becomes
"verified" when somebody quotes it six months later. Do not write it.

## Setting the machine up

1. **Debian stable.** `FML-ADR-022` selects the current Debian stable release
   at build time; at SAD issue that is Debian 13.6 "trixie". Not OpenWrt, by
   decision. Not testing or unstable.
2. **The lint toolchain**, until `tools/lint.sh` skips nothing.
   `tools/install-deps.sh` installs it. See above.
3. **`batctl`, `iw`, `wpasupplicant`, `tcpdump`, `iputils-arping`** for the
   network plane work. `wpasupplicant` was missing from this list until
   2026-08-31, after `FML-ADR-061` had already been decided on a measurement
   that needs it; `test/bench/keyed-mesh.sh` will not run without it.
   These are still not installed by `tools/install-deps.sh`: it installs what
   checks the repository, and these drive a node.
4. **The LoRa bench**, if you are working that plane:
   `tools/install-deps.sh --only lora`. It installs `docker.io`, the pinned
   `meshtasticd` image and the pinned Meshtastic client into `.venv-lora`.
5. **Git identity, Conventional Commits and a `Signed-off-by` line.** See
   `CONTRIBUTING.md`. A `Refs:` trailer is required only where a change adds or
   removes a decision citation in code.

## Four things to check before you build anything

This is the highest-value hour available on this machine. Every item below is a
fact this repository currently holds from a single Ubuntu Azure kernel used by
GitHub hosted runners, which is not the baseline operating system.

**1. Does the stock Debian kernel carry `batman-adv`?**

```sh
modinfo batman-adv
```

`os/image/manifest/packages.list` records that it is absent from a stock cloud
kernel's base module set and ships on Ubuntu in `linux-modules-extra`. Debian
has no such package. Either answer is a finding, and it belongs in that file.

**2. Does the stock Debian kernel support `BATMAN_V`? This one is
load-bearing.**

```sh
sudo modprobe batman-adv
sudo batctl routing_algo          # lists the algorithms actually available
```

`FML-ADR-053` makes BATMAN-IV the baseline, and one half of its argument is
that `BATMAN_V` is simply not compiled into the stock kernel:

```text
batman_adv: Routing algorithm 'BATMAN_V' is not supported
```

That was observed on the Ubuntu Azure kernel.

**Answered on 2026-08-30: Debian's kernel does enable it.** On Debian 13,
kernel `6.12.105+deb13-amd64`, `batman-adv` 2024.2, the default is `BATMAN_IV`,
selecting `BATMAN_V` succeeds, and an interface created while it is selected
comes up with no complaint. So the availability half of `FML-ADR-053`'s
argument does not hold on the baseline operating system. See
`docs/evidence/TBR-LINUX-01/2026-08-30-batman-v-available-on-debian.md`.

Run it yourself anyway if your kernel differs from that one. The point of the
check is the kernel in front of you.

**Record the finding. Do not switch.** `FML-ADR-053` is a
`SELECTED PLANNING BASELINE` and its fallback names two criteria, both owned by
`TBR-RF-01`: evidence of a usable driver throughput estimate, **and**
demonstrably poor BATMAN-IV path selection. Availability alone is neither, and
the finding above changed the **cost** of a future switch, not the case for
one. The surviving half of the argument is the stronger half: nothing yet
knows whether a HaLow driver reports a usable throughput estimate at all.

**3. Do the module and `batctl` versions agree?**

```sh
modinfo batman-adv | grep ^version
batctl -v
```

CI ran module `2025.3` against batctl `2024.0`. `FML-ADR-040` makes the kernel
module, the driver, the firmware and the required userspace one compatibility
set, versioned and promoted together. A mismatch is data for `os/kernel/PINS.md`,
not a nuisance to work around.

**4. Does `mac80211_hwsim` exist?**

```sh
modinfo mac80211_hwsim
```

It is the gate on roadmap item 1.7. If it is present, 802.11s becomes testable
for the first time in this program.

**5. Is there a container runtime, and can it pull by digest?**

```sh
docker run --rm hello-world
```

`.github/workflows/lora-probe.yml` runs `meshtasticd` from an OCI image pinned
by digest, because the daemon is in neither the Debian nor the Ubuntu archive.
Reproducing that probe locally needs a runtime. If Debian's packaging differs
from the runner's, say so in the probe rather than working around it silently.

Record each answer where it belongs — `packages.list`, `os/kernel/PINS.md`, or
an ADR — not in a chat reply. A finding that lives only in a conversation is
lost the moment the session ends.

## What is already established, and exactly what it rests on

Everything below is `SIMULATED`. The basis column is there so you neither
re-derive it nor over-trust it.

| Established | Basis |
| --- | --- |
| A three-node batman-adv mesh forms and routes two hops | `veth` in network namespaces, hosted CI, `.github/workflows/mesh-probe.yml` |
| ARP resolves across the mesh unaided, caches deleted | Same run, asserted rather than printed |
| Warm-up is 2.150s at one hop, 4.391s at two | Same, and asserted on every run against a ten second bound |
| Bridge loop avoidance was the entire warm-up | 31.5s against 2.150s, one variable, both legs of one run, `FML-ADR-056` |
| Hard interface MTU is 1560 | The kernel names the figure on every interface add |
| `BATMAN_V` is unavailable | One kernel, not the baseline one. See check 2 above. |
| The LoRa plane runs with no radio | Two `meshtasticd` nodes in simulation, a text message asserted across, `.github/workflows/lora-probe.yml` |
| An EUD behind one MULE reaches an EUD behind another | Two hops over `veth`, with a negative control proving the bridge is what carries it, and the far node holding the EUD as a **global** translation-table entry |
| Changing a node's configuration reboots `meshtasticd` | Same probe. The re-exec fails in the container, so the process exits; the probe supervises its nodes for that reason |

The link layer in every one of those is a `veth` pair: a perfect wire, with no
propagation, loss, contention, rate adaptation, desense or range. Every quantity
`TBR-RF-01`, `TBR-RF-02` and `TBR-RF-03` exist to measure is absent.

## The pattern worth copying

Both probes assert rather than print, and the EUD test goes one better: it
carries its **own negative control**. Before the mesh interface joins the
bridge, the run fails if the two EUDs can already reach each other, because a
passing ping afterwards would then prove nothing about the bridge.

`AGENTS.md` requires a new check to be watched failing. That is usually done
once, by hand, and then trusted forever. A check that watches itself fail on
every run is strictly better, costs one extra step, and is the shape to reach
for when you add the next one.

## One thing to read before you touch networking

**The EUD access point is bridged into the mesh's layer 2 domain.** SAD section
4.3 says so directly, and it is the reason peer ATAK multicast traverses the
mesh and clients need no MANET routing awareness. Two MULEs with five EUDs each
are one flat broadcast domain: a frame from one team member to another two
nodes away is a layer 2 path that `batman-adv` forwards.

This was got wrong once, in this repository, by reading `FML-ADR-045` — which
separates *radio functions* — as though it separated layer 2 domains. Two ADRs
were written on the false premise and both are superseded, by `FML-ADR-056` and
`FML-ADR-057`. A validation check was written from the same premise and
forbade the baselined architecture until it was corrected.

So before designing anything that touches the access point, the bridge, or
addressing: read SAD section 4.3 first, then `FML-ADR-056`. They are short and
they settle more than the surrounding ADRs do.

## Where things stand in git

`main` carries pull requests 1 and 2. Both are merged and closed.

A merged pull request cannot track new work and must not be reused. New work
goes on a new branch and gets a new pull request. The Lint workflow triggers on
`pull_request`, so work pushed to a branch with no open pull request runs no CI
at all; do not read a quiet Actions tab as a green one.

## How not to waste the session

`docs/ROADMAP-DEV.md` has a section called "How this program actually gets
things wrong". It is six real failures from this repository, and a new
contributor will make them again. Read it; it is shorter than the time it saves.

One addition applies only on a real machine. **Your machine has state between
commands and a CI job does not.** A test can pass because of a `modprobe`, an
`ip link`, or an install you did by hand and forgot. That is how a result
becomes unreproducible without anybody noticing.

Anything that has to hold belongs in a script, a systemd unit, or a test
fixture — never in your shell history. When something works, the next step is
to prove it works from nothing.

## Lab-vs-field fidelity: what the bench stands in for

The bench mimics the field prototype closely enough that moving to the CM4
prototype is a node-descriptor swap, not a code rewrite (`nodes/lab-bench/` vs
`nodes/mule-v001/`, FML-ADR-045). Code and bring-up reference logical **roles**;
only the `interfaces` map changes. What each role uses, and where the fidelity
stops:

| Role | Field prototype | Lab bench (`nodes/lab-bench/`) | What carries / what does not |
| --- | --- | --- | --- |
| `eud_ap` | onboard CYW43455 (integrated) | **descriptor says** onboard `rtw89_8852be` (`wlp2s0`); **the box is running** the RTL8812AU USB adapter (`wlx…`) as AP. See the deviation note below. | Role + integrated-radio-as-AP faithful (ADR-045) **when the descriptor holds**. The **chip differs**, so chip-specific AP behaviour does not carry. |
| `mesh` | QCA6174A on M.2 (`ath10k`) | `mac80211_hwsim` (`wlan0`) | 802.11s + BATMAN-IV + the `mac80211` code path are **real**. The **RF medium is simulated** — no airtime, contention, range, or desense. RF trades stay open. |
| `wan` | Ethernet (USB-C-to-Ethernet) / Tailscale | **descriptor says** RTL8812AU USB client (`wlx…`); **the box is running** the onboard `rtw89_8852be` (`wlp2s0`) as the client, and it holds the default route. **Stand-in** either way. | Role faithful; the **medium differs** (Wi-Fi client vs wired). Rebinds to the Ethernet device with a one-line descriptor change. |
| `halow`, `lora` | dedicated radios | **none** — faked on the software digital twin | Logic exercised against fakes; says nothing about the radios. |
| service plane | rootless Quadlet units from `services/catalog/`, arm64 digests (FML-ADR-029) | `podman start` of pre-built containers (`mule-stack-up.sh`) | Service *behaviour* carries; the *deployment mechanism* (Quadlet/rootless/digest-pinning) does not. |
| link config | `systemd-networkd` owns links (FML-ADR-059) | NetworkManager present; bring-up uses `hostapd`/`nftables`/`dnsmasq` directly | The AP/firewall/DHCP mechanisms match the field templates (`os/config/`); full networkd link ownership is not yet mirrored on this NM-managed box. |

**Nothing here is `HARDWARE-VERIFIED`.** Because the RF medium is simulated and
the chips differ, every result on this bench is `LAB` / `SIMULATED` at best.
`HARDWARE-VERIFIED` needs the qualified article over the air.

**AP + mesh are kept on separate radios.** Consolidating them onto one radio to
free the M.2 slot (`TBR-RF-03`, `TBR-CARRIER-01`) is OPEN and unproven — the
RTL8812AU has no mesh mode at all, and `hwsim` cannot measure the airtime
contention the trade names. The bench must not assume consolidation.

### A real coexistence limit this bench found (2026-09-14)

Bringing the `eud_ap` up on the onboard radio on **2.4 GHz** while `wan` is the
**2.4 GHz USB client** dropped the box's default route: two co-located 2.4 GHz
radios desense each other, the client hiccupped, and NetworkManager pulled the
route. `LAB`/`UNVERIFIED` — an artefact of the bench's stand-in WAN, not a field
behaviour (the field WAN is Ethernet, a different medium entirely).

Mitigation, validated on this box: put the AP on **5 GHz** (the onboard chip
advertises Band 2; `nodes/lab-bench/node.yml` sets `ap_channel: 36`). With the AP
on ch36 and the WAN client on 2.4 GHz, all three roles — `eud_ap` (onboard, 5 GHz),
`mesh` (hwsim, batman-adv), `wan` (USB, 2.4 GHz) — run concurrently with the
uplink intact. When the Ethernet WAN cable is available, this constraint
disappears and the bench matches the field's wired-WAN topology directly.

### The mitigation is not currently in force (2026-10-02)

**The descriptor and the box disagree, and the box is running the rejected
configuration.** Observed directly: `wlx…` is `type AP` on **channel 11**
(2.4 GHz) and `wlp2s0` is `type managed` on **channel 4** (2.4 GHz) holding the
default route. That is two co-located 2.4 GHz radios — the arrangement the
2026-09-14 experiment above says drops the uplink — and `ap_channel: 36` in
`nodes/lab-bench/node.yml` is not what the AP is using.

This is not drift nobody recorded. `docs/bench-service-bringup.md` notes that a
later reboot observation restored "the earlier interface roles: USB adapter as
AP and onboard WiFi as management". The descriptor and the table above were
written for the 2026-10-01 arrangement and were never updated when it was
reverted.

Two consequences worth knowing before anyone uses this bench:

- **`test/bench/mule-ap-up.sh` will refuse to run here**, and refusing is
  correct. It resolves `eud_ap` to `wlp2s0` from the descriptor, and `wlp2s0` is
  the current default-route device, which its guard explicitly rejects so it
  cannot cannibalise the box's uplink. The failure is safe, not silent: it does
  **not** configure the wrong radio.
- **`AGENTS.md`: "A bench must be configured the way the program decided."** A
  rig left in a configuration the program examined and moved away from is not
  neutral; it is testing the option that was rejected. Any coexistence or
  uplink-stability observation taken on this box today is taken under the
  2026-09-14 failure condition.

Resolving it is a choice between two defensible things — put the AP back on the
onboard radio at ch36 as the descriptor says, or accept USB-as-AP and update the
descriptor and this table to match. It is recorded rather than silently picked,
because the second option also discards the 5 GHz mitigation and that should be
a decision rather than a side effect.

One clarification the experiment settled: the agent's control path does **not**
ride the box's internet WAN — the box losing its default route does not end the
session. So WAN experiments are recoverable in place, not session-fatal.
