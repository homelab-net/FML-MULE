# Evidence for TBR-DATA-01

**Trade:** How is a US reference-point corpus built, kept and cut to a node's AOR
at setup

**Trade file:** `docs/trades/TBR-DATA-01-how-is-a-us-reference-point-corpus-built-kept-and-cut-to-a-node-s-aor-at-setup.md`

**Current contents:** one desk survey,
[`2026-12-21-source-survey.md`][survey]: the public US sources that hold the
points, their size, national counts and terms as read on the day, and how ATAK
and iTAK import a data overlay. **It is the trade's closure evidence item 1 and
nothing more.** No corpus has been built, no cut tested, and no package has
reached a phone. The trade stays `OPEN`.

**What closure demands** (the trade's Closure gate, written 2026-12-21 before the
work): a corpus built for one state with its counts checked against the source;
tests that the package holds every corpus entity inside `aor_bbox` and none
outside, across cell edges and corners; a position check of 50 Tier 1 points; the
package shown on ATAK and iTAK, pushed by OpenTAKServer and imported by hand; a
log of every host setup fetched from; a build with no WAN; and an ADR.

**Kept out of this directory:** any deployment or exercise location, and any
count or extract for a particular area. Every figure here is national.

[survey]: 2026-12-21-source-survey.md
