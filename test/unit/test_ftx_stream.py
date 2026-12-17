"""The offline stream probe rejects false passes without logging chat."""

import runpy
from pathlib import Path

import pytest

LAB = Path(__file__).resolve().parents[1] / "ftx-2027-iec"


def test_stream_requires_positive_revocation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(LAB))
    expect = runpy.run_path(str(LAB / "history_smoke.py"))["expect_event"]
    revoked = [b"event: revoked\n", b"data: {}\n", b"\n"]
    chat = [b"event: chat\n", b'data: {"text":"private"}\n', b"\n"]
    expect(iter([b"event: heartbeat\n", b"data: {}\n", b"\n", *revoked]), "revoked")
    for stream in (
        [],
        chat + revoked,
        revoked[:-1],
        [b"event: renew\n", b"data: {}\n", b"\n"],
    ):
        with pytest.raises(RuntimeError, match="stream") as exc:
            expect(iter(stream), "revoked")
        assert "private" not in str(exc.value)
