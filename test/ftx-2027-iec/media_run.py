#!/usr/bin/env python3
r"""Find how many phones can watch a picture feed or video through a node.

Nothing here is part of a node. ``serve`` is a throwaway feed for a bench node:
one phone or sensor sends, everyone watching gets the newest frame, and a viewer
that falls behind skips frames instead of queueing them. With --upstream, it
fetches each feed once from another node and shares it out locally.

    media_run.py serve [--port 5998] [--upstream 10.77.0.1]
    media_run.py watch --send-to 10.77.0.1 --watch-at 10.77.0.2 \\
        --kind picture --viewers 1,4,8,16 --seconds 15

One computer plays every phone over one Wi-Fi connection, so this measures the
node and its link, not how many phones its access point accepts. Sizes are
assumptions, named in KINDS. A result is SIMULATED.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import socket
import struct
import time
from dataclasses import dataclass, field
from typing import Any

PORT = 5998
#: name -> (bytes in a frame, frames a second, oldest useful age in seconds).
KINDS = {
    "picture": (100_000, 1.0, 2.0),
    "video-500k": (4_167, 15.0, 1.0),
    "video-1m": (8_333, 15.0, 1.0),
    "video-2m": (16_667, 15.0, 1.0),
}
#: A step passes if this share of the due frames arrived, each in time.
SHARE = 0.95
HEAD = struct.Struct("!Id")
FRAME_MAX = 4 * 1024 * 1024
RETRY_S = 1.0
#: What the kernel may hold for one viewer: old frames wait there unseen.
SEND_BUFFER = 64 * 1024


async def read_frame(reader: asyncio.StreamReader) -> tuple[float, bytes]:
    """Return when a frame was sent, by the sender's clock, and the frame."""
    size, at = HEAD.unpack(await reader.readexactly(HEAD.size))
    if size > FRAME_MAX:
        raise ValueError(f"a frame of {size} bytes")
    return at, await reader.readexactly(size)


class Feed:
    """The newest frame of one feed."""

    def __init__(self) -> None:
        """Start with no frame."""
        self.number, self.frame = 0, b""
        self.fresh = asyncio.Condition()

    async def put(self, at: float, body: bytes) -> None:
        """Replace the frame and wake everyone who waits for it."""
        async with self.fresh:
            self.number, self.frame = self.number + 1, HEAD.pack(len(body), at) + body
            self.fresh.notify_all()

    async def after(self, number: int) -> tuple[int, bytes]:
        """Wait for a frame newer than this one. Skip those missed."""
        async with self.fresh:
            await self.fresh.wait_for(lambda: self.number > number)
            return self.number, self.frame


class Server:
    """Takes feeds and gives each viewer the newest frame."""

    def __init__(self, upstream: str | None, port: int) -> None:
        """Remember where to fetch feeds nobody here sends."""
        self.upstream, self.port = upstream, port
        self.feeds: dict[str, Feed] = {}
        self.fetching: dict[str, asyncio.Task[None]] = {}

    async def fetch(self, name: str) -> None:
        """Copy one feed from the other node, once for everyone here."""
        while True:
            with contextlib.suppress(OSError, EOFError):
                reader, writer = await asyncio.open_connection(self.upstream, self.port)
                writer.write(f"WATCH {name}\n".encode())
                try:
                    while True:
                        await self.feeds[name].put(*await read_frame(reader))
                finally:
                    writer.close()
            await asyncio.sleep(RETRY_S)

    async def one(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Serve one connection."""
        with contextlib.suppress(OSError, EOFError, ValueError):
            verb, name = (await reader.readline()).decode().split()
            feed = self.feeds.setdefault(name, Feed())
            if verb == "SEND":
                while True:
                    await feed.put(*await read_frame(reader))
            if self.upstream and name not in self.fetching:
                self.fetching[name] = asyncio.create_task(self.fetch(name))
            # Little is held for a slow viewer, so what it gets next is new.
            writer.transport.set_write_buffer_limits(high=0)
            sock = writer.get_extra_info("socket")
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SEND_BUFFER)
            number = 0
            while True:
                number, frame = await feed.after(number)
                writer.write(frame)
                await writer.drain()
        writer.close()


@dataclass
class Count:
    """What the viewers of one step got."""

    due: int
    limit: float
    ages: list[float] = field(default_factory=list)
    size: int = 0

    def result(self, seconds: float) -> dict[str, Any]:
        """Return the figures and whether they pass."""
        ages = sorted(self.ages)
        good = sum(a <= self.limit for a in ages)
        return {
            "in_time_pct": round(100 * good / self.due, 1) if self.due else 0.0,
            "age_s_95": round(ages[len(ages) * 95 // 100], 2) if ages else None,
            "to_viewers_mbit_s": round(self.size * 8 / 1e6 / seconds, 1),
            "ok": bool(self.due) and good >= SHARE * self.due,
        }


async def send(host: str, name: str, kind: str, port: int) -> None:
    """Play the phone or sensor that sends."""
    size, rate, _ = KINDS[kind]
    _, writer = await asyncio.open_connection(host, port)
    try:
        writer.write(f"SEND {name}\n".encode())
        due = time.monotonic()
        while True:
            writer.write(HEAD.pack(size, time.monotonic()) + os.urandom(size))
            await writer.drain()
            due = max(due + 1 / rate, time.monotonic())
            await asyncio.sleep(due - time.monotonic())
    finally:
        writer.close()


async def watch(host: str, name: str, port: int, count: Count, since: float) -> None:
    """Play one phone that watches. Count nothing sent before ``since``."""
    reader, writer = await asyncio.open_connection(host, port)
    try:
        writer.write(f"WATCH {name}\n".encode())
        while True:
            at, body = await read_frame(reader)
            if at >= since:
                count.ages.append(time.monotonic() - at)
                count.size += len(body)
    finally:
        writer.close()


async def step(a: argparse.Namespace, viewers: int) -> dict[str, Any]:
    """Run one number of viewers and return what they got."""
    _, rate, limit = KINDS[a.kind]
    name = f"{a.kind}-{os.urandom(3).hex()}"
    since = time.monotonic() + a.settle
    count = Count(int(a.seconds * rate) * viewers * a.feeds, limit)
    jobs = []
    for n in range(a.feeds):
        jobs.append(send(a.send_to, f"{name}-{n}", a.kind, a.port))
        jobs += [
            watch(a.watch_at, f"{name}-{n}", a.port, count, since)
            for _ in range(viewers)
        ]
    tasks = [asyncio.create_task(j) for j in jobs]
    # Frames sent near the end still get their full time to arrive.
    done, _ = await asyncio.wait(
        tasks, timeout=a.settle + a.seconds, return_when=asyncio.FIRST_EXCEPTION
    )
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    failed = [repr(t.exception()) for t in done if t.exception()]
    told = {"kind": a.kind, "feeds": a.feeds, "viewers": viewers}
    if failed:
        return {**told, "ok": False, "error": failed[0]}
    return {**told, **count.result(a.seconds)}


async def climb(a: argparse.Namespace) -> list[dict[str, Any]]:
    """Add viewers until a step fails."""
    results = []
    for viewers in a.viewers:
        results.append(await step(a, viewers))
        print(json.dumps(results[-1]), flush=True)
        if not results[-1]["ok"] and not a.all:
            break
    return results


async def serve(a: argparse.Namespace) -> None:
    """Serve until stopped."""
    server = await asyncio.start_server(Server(a.upstream, a.port).one, port=a.port)
    async with server:
        await server.serve_forever()


def numbers(text: str) -> list[int]:
    """Read numbers with commas between them."""
    return [int(part) for part in text.split(",")]


def main() -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = p.add_subparsers(dest="do", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--upstream", help="the node to fetch feeds from, once each")
    w = sub.add_parser("watch")
    w.add_argument("--send-to", required=True)
    w.add_argument("--watch-at", required=True)
    w.add_argument("--kind", choices=KINDS, default="picture")
    w.add_argument("--feeds", type=int, default=1)
    w.add_argument("--viewers", type=numbers, default=[1, 4, 8, 16])
    w.add_argument("--seconds", type=float, default=15)
    w.add_argument("--settle", type=float, default=2)
    w.add_argument("--all", action="store_true", help="go on after a step fails")
    for one in (s, w):
        one.add_argument("--port", type=int, default=PORT)
    a = p.parse_args()
    if a.do == "serve":
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(serve(a))
        return 0
    return 0 if all(r["ok"] for r in asyncio.run(climb(a))) else 1


if __name__ == "__main__":
    raise SystemExit(main())
