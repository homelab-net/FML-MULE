# Hardware a node can use

Setup finds this node's radios and network ports, gives each a job, and lets you change it
(backlog B-28). `os/ftx-2027-iec/ftx_hardware.py show`, run on the node, prints the same list.

## How a part is judged

- **Ordinary Wi-Fi** by what Linux says it can do (`iw phy NAME info`), not by its maker. For
  phones it needs the `AP` mode and a 2.4 GHz channel. To link nodes it needs the `mesh point`
  mode and the region's mesh channel.
- **HaLow** by its driver, `morse`. It needs its own access program and a smaller packet size, so
  what `iw` says is not enough.
- **Network ports** are every other wired port. A built-in port is suggested before a USB one.

## What we can claim

"Tested" means a real link on our bench carried traffic. "Should work" means only that Linux says
it can.

| Part | Driver | Job | Standing |
| --- | --- | --- | --- |
| Raspberry Pi 4 built-in Wi-Fi | `brcmfmac` | Phones | Tested |
| Alfa adapter | `mt76x2u` | Link to other nodes, 5 GHz | Tested |
| HaLow HAT | `morse` | Link to other nodes, long range | Tested |
| Raspberry Pi 4 network port | `bcmgenet` | Cable | Tested |
| Another adapter with the modes above | any other | Phones or link | Should work, not tested |
| Another maker's HaLow radio | any other | None | Not supported |
| LoRa HAT | none | None | Not supported. Use a LoRa radio on USB |
| An adapter that can only join a network | any | None | Setup says so and does not use it |

## What setup does with an unusual node

| What it finds | What happens |
| --- | --- |
| Adapters under other names (`wlp2s0`, `enp3s0`) | It uses those names |
| Two adapters of one kind | The link is tied to one adapter's address, so they cannot swap (B-38) |
| One adapter only | It makes the phones' Wi-Fi. Link the nodes by cable |
| No adapter that can make a Wi-Fi | The installer says so, and how to finish without one |
| A part unplugged after you chose it | The page says so and suggests again from what is left |

Replacing an adapter that is tied to its address means setting the node up again.

**Not tested on hardware:** every row of this second table. The first, second and last rows were run
once on a virtual PC with simulated adapters (`SIMULATED`, 2026-12-29); a part pulled out after setup
was named on the host's page, with what it stops and what to do. The other two have unit tests only.
The table changes when a real adapter has carried a link.
