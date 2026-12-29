"""The step that replaces OpenTAKServer's published administrator password."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os/ftx-2027-iec"))
import ots_bootstrap as boot  # noqa: E402

NEW = "chosen-in-the-wizard"


class Server:
    """Stands in for OpenTAKServer's sign-in and password change."""

    def __init__(self, password: str, answers: list[Any]) -> None:
        """Answer each change with (applied, status), or raise it."""
        self.password, self.answers, self.changes = password, answers, 0

    def post(self, path: str, body: dict[str, str]) -> tuple[int, dict]:
        """Answer one request."""
        if path == "/api/login":
            return (200 if body.get("password") == self.password else 400), {}
        self.changes += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        applied, status = answer
        if applied:
            self.password = body["new_password"]
        return status, {}


def run(server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    """Run the step against the server, without waiting."""
    monkeypatch.setattr(boot.Api, "post", lambda _self, p, b: server.post(p, b))
    monkeypatch.setattr(boot.time, "sleep", lambda _s: None)
    env = tmp_path / "admin.env"
    env.write_text(f"OTS_ADMIN_PASSWORD={NEW}\n")
    old = tmp_path / "admin.previous"
    old.write_text("OTS_ADMIN_PASSWORD=setup-mode\n")
    return boot.main(["--secrets", str(env), "--previous", str(old)])


@pytest.mark.parametrize(
    ("password", "answers", "changes"),
    [
        (boot.DEFAULT_PASSWORD, [(True, 200)], 1),
        ("setup-mode", [(True, 200)], 1),
        (NEW, [], 0),
        # BB-113: changed, but answered 401; nginx then never started.
        (boot.DEFAULT_PASSWORD, [(True, 401)], 1),
        (boot.DEFAULT_PASSWORD, [(False, 401), (True, 200)], 2),
        (boot.DEFAULT_PASSWORD, [ConnectionResetError("restarting"), (True, 200)], 2),
    ],
)
def test_the_password_is_judged_by_whether_it_works(
    password: str,
    answers: list[Any],
    changes: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A restart of the TAK server during the step no longer ends it."""
    server = Server(password, answers)
    assert run(server, tmp_path, monkeypatch) == 0
    assert (server.password, server.changes) == (NEW, changes)


def test_a_password_that_never_changes_fails_the_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The published password must never stay in use without a failure."""
    server = Server(boot.DEFAULT_PASSWORD, [(False, 401)] * boot.CHANGE_TRIES)
    assert run(server, tmp_path, monkeypatch) == 1
    assert server.changes == boot.CHANGE_TRIES
