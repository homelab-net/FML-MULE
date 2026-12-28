"""The picture and video load test (test/ftx-2027-iec/media_run.py)."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "test/ftx-2027-iec"))

import media_run


async def _serving(upstream: str | None = None, port: int = 0) -> tuple[object, int]:
    kept = media_run.Server(upstream, port)
    server = await asyncio.start_server(kept.one, "127.0.0.1")
    return (server, kept), server.sockets[0].getsockname()[1]


def test_a_slow_viewer_gets_the_newest_frame_not_a_queue() -> None:
    async def run() -> tuple[int, bytes]:
        feed = media_run.Feed()
        for body in (b"one", b"two", b"three"):
            await feed.put(1.0, body)
        return await feed.after(1)

    number, frame = asyncio.run(run())
    assert number == 3
    assert frame.endswith(b"three")


def test_a_step_passes_only_when_enough_frames_are_in_time() -> None:
    count = media_run.Count(due=100, limit=1.0, ages=[0.1] * 95 + [1.5] * 5)
    assert count.result(10)["ok"]
    late = media_run.Count(due=100, limit=1.0, ages=[0.1] * 94 + [1.5] * 6)
    assert not late.result(10)["ok"]
    missing = media_run.Count(due=100, limit=1.0, ages=[0.1] * 94)
    assert not missing.result(10)["ok"]
    assert not media_run.Count(due=0, limit=1.0).result(10)["ok"]


def test_the_other_node_sends_one_copy_however_many_watch() -> None:
    async def run() -> tuple[int, list[bytes]]:
        (first, source), port = await _serving()
        (second, near), near_port = await _serving("127.0.0.1", port)
        asked = 0

        class Counting(dict):  # type: ignore[type-arg]
            def setdefault(self, name: str, feed: object = None) -> object:
                nonlocal asked
                asked += 1
                return dict.setdefault(self, name, feed)

        source.feeds = Counting()
        _, sender = await asyncio.open_connection("127.0.0.1", port)
        sender.write(b"SEND cam\n")
        await sender.drain()
        viewers = []
        for _ in range(5):
            reader, writer = await asyncio.open_connection("127.0.0.1", near_port)
            writer.write(b"WATCH cam\n")
            viewers.append((reader, writer))  # a dropped writer closes
        await asyncio.sleep(0.2)
        sender.write(media_run.HEAD.pack(4, 1.0) + b"here")
        got = [
            (await asyncio.wait_for(media_run.read_frame(r), 5))[1] for r, _ in viewers
        ]
        for task in near.fetching.values():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        first.close()
        second.close()
        return asked, got

    asked, got = asyncio.run(run())
    assert got == [b"here"] * 5
    assert asked == 2  # the sender, and the other node once


def test_a_real_run_counts_what_arrived(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(media_run.KINDS, "picture", (1000, 20.0, 1.0))

    async def run() -> dict[str, object]:
        (server, _), port = await _serving()
        a = argparse.Namespace(
            kind="picture",
            feeds=1,
            seconds=1.0,
            settle=0.2,
            port=port,
            send_to="127.0.0.1",
            watch_at="127.0.0.1",
        )
        told = await media_run.step(a, 3)
        server.close()
        return told

    told = asyncio.run(run())
    assert told["ok"], told


def test_a_node_that_does_not_answer_is_a_failed_step() -> None:
    a = argparse.Namespace(
        kind="picture",
        feeds=1,
        seconds=0.5,
        settle=0.1,
        port=1,
        send_to="127.0.0.1",
        watch_at="127.0.0.1",
    )
    told = asyncio.run(media_run.step(a, 1))
    assert not told["ok"]
    assert "error" in told
