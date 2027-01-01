"""Tests for the onboarding run (test/ftx-2027-iec/onboarding_run.py)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os" / "ftx-2027-iec"))
sys.path.insert(0, str(ROOT / "test" / "ftx-2027-iec"))
import ftx_setup as su  # noqa: E402
import onboarding_run as run  # noqa: E402


class FakePhone:
    """A phone whose join form is refused with the setup page's own words."""

    def ask(self, link: str) -> tuple[int, str, bytes]:
        """Return the empty form."""
        return 200, link, b'<input name=once value="abc-1">'

    def form(self, link: str, **_fields: str) -> tuple[int, str, bytes]:
        """Refuse what was typed."""
        return 400, link, su.problem("That code is not right.").encode()


def test_it_reads_why_the_join_form_said_no() -> None:
    # BB-193: the message got role=alert, and the run then called a refusal a fault.
    link = "https://ots.test/join/"
    phone = FakePhone()
    status, _, _, why = run.submit("https://ots.test", link, "ann", "X", phone)  # type: ignore[arg-type]
    assert (status, why) == (400, "That code is not right.")
