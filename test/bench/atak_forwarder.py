"""CoT other than positions and chat over Meshtastic's ATAK_FORWARDER port (257).

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/, backlog B-20): map pins and
other markers between the TAK server and phones off the Wi-Fi that reach the
mesh with their own radio. The LoRa gateway (fml-lora-gw.py) imports this; it
needs no radio library, so it is tested on any machine.

What the two phone apps put on port 257 on firmware 2.7.x, read from their
source on 2026-12-14 (Meshtastic ATAK plugin 1.1.42, Meshtastic-Apple 2.7.30):

- Both compress the CoT XML with zlib (78 xx header). The iOS codec is called
  EXICodec "for historical reasons - now uses zlib for Android compatibility"
  (EXICodec.swift); the plugin compresses "to zlib format for cross-platform
  compatibility" (MeshtasticMapComponent.java).
- A small event goes in one packet. The plugin sends the bare zlib bytes when
  they are under 233; iOS sends a transfer type byte (0x00, CoT) and the zlib
  bytes when that is under 233 (GenericCoTHandler.swift). Each app's receiver
  reads only its own form, so this module writes both and reads both.
- A larger event is fountain coded (LT codes): the type byte and the zlib bytes
  are split into K source blocks and sent as more than K coded blocks, each
  with an 11-byte header ("FTN", 24-bit transfer id, 16-bit seed, K, 16-bit
  length). Both apps use the same generator, java.util.Random, the same robust
  soliton distribution and the same seeds, but different block sizes: the
  plugin 214 bytes (FountainPacket.MAX_PAYLOAD_SIZE), iOS 220
  (FountainConstants.blockSize), and iOS drops a block of any other size. So
  this module reads any block size and writes one transfer per app.
- The receiver answers a completed transfer with a 19-byte COMPLETE ack to the
  sender ("FTN", id, 0x02, blocks received, 0, first 8 bytes of the SHA-256 of
  the decoded data); without it the sender retries up to three times.

iOS's robust soliton code fails for K = 1 (Swift range 2...1), so a transfer is
never sent with one source block: an event that fits one block goes direct.
"""

from __future__ import annotations

import hashlib
import math
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field

#: Meshtastic's ATAK_FORWARDER port number (portnums.proto).
PORT = 257
#: Fountain packet magic, "FTN" (FountainPacket.MAGIC, FountainConstants.magic).
MAGIC = b"FTN"
#: Data block header: magic, transfer id (3), seed (2), K (1), length (2).
DATA_HEADER = 11
#: Ack packet: magic, transfer id (3), type (1), received (2), needed (2), hash (8).
ACK_SIZE = 19
ACK_COMPLETE = 0x02
ACK_NEED_MORE = 0x03
#: Transfer type bytes: CoT and file, and the ASCII forms iOS once used
#: (Constants.java TRANSFER_TYPE_*).
TYPE_COT, TYPE_FILE, TYPE_COT_ASCII, TYPE_FILE_ASCII = 0x00, 0x01, 0x30, 0x31
#: Each app sends one packet when its payload is under this many bytes.
DIRECT_LIMIT = 233
#: Block sizes: the ATAK plugin's and the iOS app's.
PLUGIN_BLOCK = 214
IOS_BLOCK = 220
#: The largest event this gateway decompresses or reassembles. The plugin's
#: own limit is 64 KB; a map pin is a few hundred bytes.
MAX_EVENT_BYTES = 16 * 1024
#: Robust soliton parameters, the same in both apps (c = 0.1, delta = 0.5).
SOLITON_C, SOLITON_DELTA = 0.1, 0.5
#: How long an incomplete transfer is kept (the apps keep five minutes).
RECEIVE_TIMEOUT_S = 300.0

_MASK48 = (1 << 48) - 1


class JavaRandom:
    """java.util.Random, bit for bit: the generator both apps seed per block."""

    def __init__(self, seed: int) -> None:
        """Seed as Java's constructor does."""
        self.seed = (seed ^ 0x5DEECE66D) & _MASK48

    def next(self, bits: int) -> int:
        """Advance the generator; return the top bits as a signed 32-bit int."""
        self.seed = (self.seed * 0x5DEECE66D + 0xB) & _MASK48
        r = self.seed >> (48 - bits)
        r &= 0xFFFFFFFF
        return r - (1 << 32) if r >= 1 << 31 else r

    def next_int(self, bound: int) -> int:
        """Return Java's nextInt(bound)."""
        if bound & -bound == bound:
            return (bound * self.next(31)) >> 31
        while True:
            bits = self.next(31)
            val = bits % bound
            # Java's overflow test: bits - val + (bound - 1) < 0 in 32 bits.
            t = (bits - val + bound - 1) & 0xFFFFFFFF
            if t < 1 << 31:
                return val

    def next_double(self) -> float:
        """Return Java's nextDouble()."""
        return ((self.next(26) << 27) + self.next(27)) * (1.0 / (1 << 53))


def soliton_cdf(k: int) -> list[float]:
    """Return the robust soliton CDF over degrees 1..k (buildRobustSolitonCDF)."""
    rho = [0.0] * (k + 1)
    tau = [0.0] * (k + 1)
    rho[1] = 1.0 / k
    for d in range(2, k + 1):
        rho[d] = 1.0 / (d * (d - 1))
    s = SOLITON_C * math.log(k / SOLITON_DELTA) * math.sqrt(k)
    threshold = math.floor(k / s)
    for d in range(1, k + 1):
        if d < threshold:
            tau[d] = s / (k * d)
        elif d == threshold:
            tau[d] = s * math.log(s / SOLITON_DELTA) / k
    mu = [rho[d] + tau[d] for d in range(k + 1)]
    z = sum(mu[1:])
    cdf, acc = [0.0] * (k + 1), 0.0
    for d in range(1, k + 1):
        acc += mu[d] / z
        cdf[d] = acc
    return cdf


def seed_for(transfer_id: int, index: int) -> int:
    """Return a block's seed (FountainCodec.generateSeed)."""
    return (transfer_id * 31337 + index * 7919) & 0xFFFF


def block_indices(seed: int, k: int, first: bool) -> list[int]:
    """Return the source blocks one coded block XORs, as the apps derive them.

    The degree is always sampled, to keep the generator in step, and then
    forced to 1 for the transfer's first block (FountainCodec.regenerateIndices).
    """
    rng = JavaRandom(seed)
    cdf = soliton_cdf(k)
    u = rng.next_double()
    degree = next((d for d in range(1, k + 1) if u <= cdf[d]), k)
    if first:
        degree = 1
    chosen: set[int] = set()
    while len(chosen) < min(degree, k):
        chosen.add(rng.next_int(k))
    return sorted(chosen)


def overhead(k: int) -> float:
    """Return the extra share of blocks the apps send for K source blocks."""
    return 0.50 if k <= 10 else 0.25 if k <= 50 else 0.15


def _xor(a: bytearray, b: bytes) -> None:
    for i in range(min(len(a), len(b))):
        a[i] ^= b[i]


def encode(data: bytes, transfer_id: int, block: int) -> list[bytes]:
    """Fountain-code data (type byte included) into data block packets."""
    k = math.ceil(len(data) / block)
    if not 2 <= k <= 255 or len(data) > 0xFFFF:
        raise ValueError(f"{len(data)} bytes cannot be sent in {block}-byte blocks")
    src = [data[i * block : (i + 1) * block].ljust(block, b"\0") for i in range(k)]
    out = []
    for i in range(math.ceil(k * (1 + overhead(k)))):
        seed = seed_for(transfer_id, i)
        payload = bytearray(block)
        for idx in block_indices(seed, k, i == 0):
            _xor(payload, src[idx])
        header = MAGIC + transfer_id.to_bytes(3, "big")
        header += struct.pack(">HBH", seed, k, len(data))
        out.append(header + bytes(payload))
    return out


def ack(transfer_id: int, received: int, decoded: bytes) -> bytes:
    """Return the COMPLETE ack a receiver sends for a decoded transfer."""
    digest = hashlib.sha256(decoded).digest()[:8]
    return (
        MAGIC
        + transfer_id.to_bytes(3, "big")
        + struct.pack(">BHH", ACK_COMPLETE, received, 0)
        + digest
    )


def inflate(raw: bytes) -> bytes | None:
    """Undo zlib (or raw deflate, which the plugin also accepts); cap the size."""
    for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
        d = zlib.decompressobj(wbits)
        try:
            out = d.decompress(raw, MAX_EVENT_BYTES + 1)
        except zlib.error:
            continue
        if len(out) > MAX_EVENT_BYTES or d.unconsumed_tail:
            return None
        if not d.eof or not out:
            continue  # not a whole stream: "MFT" inflates to nothing as raw deflate
        return out
    return None


def cot_from_payload(raw: bytes) -> bytes | None:
    """Return CoT XML from one decoded transfer or direct packet, else None."""
    if not raw:
        return None
    body = raw
    if raw[0] in (TYPE_COT, TYPE_COT_ASCII):
        body = raw[1:]
    elif raw[0] in (TYPE_FILE, TYPE_FILE_ASCII):
        return None  # a data package: not relayed
    xml = inflate(body)
    if xml is None and body.lstrip().startswith(b"<"):
        xml = body if len(body) <= MAX_EVENT_BYTES else None
    return xml


@dataclass
class _Transfer:
    k: int
    length: int
    sender: str
    started: float
    blocks: dict[int, tuple[list[int], bytes]] = field(default_factory=dict)
    done: bool = False


@dataclass
class Received:
    """What one port 257 packet came to."""

    xml: bytes | None = None  # a CoT event, complete
    reply: bytes | None = None  # an ack to send back to the sender, if any
    reason: str = ""  # why nothing came of it, for the log


class Receiver:
    """Reassemble port 257 traffic from both apps into CoT events."""

    def __init__(self) -> None:
        """Start with no transfers."""
        self.transfers: dict[tuple[str, int], _Transfer] = {}

    def add(self, raw: bytes, sender: str, now: float) -> Received:
        """Take one packet's payload from sender; return what it completes."""
        self._expire(now)
        if raw[:3] != MAGIC:
            xml = cot_from_payload(raw)
            return Received(xml=xml, reason="" if xml else "not CoT")
        if len(raw) == ACK_SIZE:
            return Received(
                reason="an ack"
            )  # for a sender; this gateway resends nothing
        if len(raw) <= DATA_HEADER:
            return Received(reason="short fountain packet")
        tid = int.from_bytes(raw[3:6], "big")
        seed, k, length = struct.unpack(">HBH", raw[6:DATA_HEADER])
        payload = raw[DATA_HEADER:]
        block = len(payload)
        if k < 1 or length > MAX_EVENT_BYTES or length > k * block:
            return Received(reason="fountain header out of range")
        key = (sender, tid)
        t = self.transfers.get(key)
        if t is None or (t.k, t.length) != (k, length):
            t = self.transfers[key] = _Transfer(k, length, sender, now)
        if t.done:
            return Received(reason="transfer already complete")
        first = seed == seed_for(tid, 0)
        t.blocks.setdefault(seed, (block_indices(seed, k, first), payload))
        decoded = self._peel(t, block)
        if decoded is None:
            return Received(reason="waiting for more blocks")
        t.done = True
        xml = cot_from_payload(decoded)
        return Received(
            xml=xml,
            reply=ack(tid, len(t.blocks), decoded),
            reason="" if xml else "not CoT",
        )

    def _peel(self, t: _Transfer, block: int) -> bytes | None:
        if len(t.blocks) < t.k:
            return None
        work = [(set(ix), bytearray(p)) for ix, p in t.blocks.values()]
        known: dict[int, bytes] = {}
        progress = True
        while progress and len(known) < t.k:
            progress = False
            for ix, p in work:
                for i in [i for i in ix if i in known]:
                    _xor(p, known[i])
                    ix.discard(i)
                if len(ix) == 1:
                    (i,) = ix
                    known[i] = bytes(p)
                    ix.clear()
                    progress = True
        if len(known) < t.k:
            return None
        return b"".join(known[i] for i in range(t.k))[: t.length]

    def _expire(self, now: float) -> None:
        old = [
            k for k, t in self.transfers.items() if now - t.started > RECEIVE_TIMEOUT_S
        ]
        for k in old:
            del self.transfers[k]


def _decodes(packets: list[bytes]) -> bool:
    r = Receiver()
    return any(r.add(p, "self", 0.0).reply for p in packets)


#: The apps a pin goes out for, each in its own form.
BOTH_APPS = ("ios", "atak")

#: Transfer ids to try before giving up on a set of blocks that decodes.
ID_TRIES = 32


def fountain(data: bytes, block: int, new_id: Callable[[], int]) -> list[bytes]:
    """Fountain-code data so that the blocks sent decode with none lost.

    The apps send K times 1.5 blocks for small K, which does not always decode
    (a 3,000-byte test in 214-byte blocks did not, in the plugin's own codec
    too). The seeds follow from the transfer id, so ids are tried until the
    blocks decode here; losing one on the air can still cost the transfer.
    """
    for _ in range(ID_TRIES):
        packets = encode(data, new_id() & 0xFFFFFF, block)
        if _decodes(packets):
            return packets
    raise ValueError("no transfer id gave decodable blocks")


def packet_count(zlib_len: int, apps: tuple[str, ...] = BOTH_APPS) -> int:
    """Return how many packets outbound() sends for zlib_len compressed bytes."""
    n = 0
    forms = {"ios": (zlib_len + 1, IOS_BLOCK), "atak": (zlib_len, PLUGIN_BLOCK)}
    for size, block in (forms[app] for app in apps):
        if size < DIRECT_LIMIT:
            n += 1
        else:
            k = math.ceil((zlib_len + 1) / block)
            n += math.ceil(k * (1 + overhead(k)))
    return n


def outbound(
    xml: bytes, new_id: Callable[[], int], apps: tuple[str, ...] = BOTH_APPS
) -> list[bytes]:
    """Return the packets that carry one CoT event to these apps.

    For each app, one packet when its form fits, else a fountain transfer with
    that app's block size.
    """
    z = zlib.compress(xml)
    ios = bytes([TYPE_COT]) + z
    packets = []
    if "ios" in apps:
        short = len(ios) < DIRECT_LIMIT
        packets += [ios] if short else fountain(ios, IOS_BLOCK, new_id)
    if "atak" not in apps:
        return packets
    if len(z) < DIRECT_LIMIT:
        packets.append(z)
    else:
        packets += fountain(bytes([TYPE_COT]) + z, PLUGIN_BLOCK, new_id)
    return packets
