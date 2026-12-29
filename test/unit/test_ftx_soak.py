"""Test what the exercise-day soak decides from its observations."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "test" / "ftx-2027-iec"))
import soak  # noqa: E402

PHONES = ["a", "b", "c"]


def everyone_sees_everyone(log: soak.Log, at: float) -> None:
    """Add one position for every ordered pair of phones at time at."""
    for r in PHONES:
        for s in PHONES:
            if r != s:
                log.positions.append((r, s, at))


def test_recovery_waits_for_the_last_pair_to_see_each_other() -> None:
    log = soak.Log()
    everyone_sees_everyone(log, 10)
    everyone_sees_everyone(log, 40)
    log.positions.append(("a", "b", 25))
    # Before the fault at 20 s counts for nothing; a-b at 25 s is not enough.
    assert soak.recovery(log, PHONES, 20) == 20


def test_a_pair_that_never_sees_each_other_again_has_not_recovered() -> None:
    log = soak.Log()
    everyone_sees_everyone(log, 10)
    log.positions += [(r, s, 50) for r in PHONES for s in PHONES if r != s != "c"]
    assert soak.recovery(log, PHONES, 20) is None


def test_chat_lost_outside_a_fault_fails_the_run_and_inside_does_not() -> None:
    log = soak.Log()
    everyone_sees_everyone(log, 10)
    log.faults.append(("eud_handler", 100))
    everyone_sees_everyone(log, 130)
    log.chats_sent = {"during": ("a", 110), "after": ("a", 200)}
    log.chats_got = [("b", "after"), ("c", "after")]
    verdict = soak.analyse(log, PHONES, 300)
    assert verdict["faults"] == [
        {
            "fault": "eud_handler",
            "at_s": 100,
            "recovered_s": 30,
            "restarted": True,
            "unseen_pairs": [],
            "ok": True,
        }
    ]
    assert verdict["chat"]["sent_outside_faults"] == 1
    assert verdict["ok"]
    log.chats_got.pop()
    verdict = soak.analyse(log, PHONES, 300)
    lost = {"from": "a", "at_s": 200, "not_got_by": ["c"]}
    assert verdict["chat"]["examples"] == {"after": lost}
    assert not verdict["ok"]


def test_a_slow_or_missing_recovery_fails_the_run() -> None:
    log = soak.Log()
    log.faults.append(("rabbitmq", 100))
    everyone_sees_everyone(log, 100 + soak.RECOVERY_LIMIT_S + 1)
    log.chats_sent = {"later": ("a", 900)}
    log.chats_got = [("b", "later"), ("c", "later")]
    assert not soak.analyse(log, PHONES, 1000)["faults"][0]["ok"]
    log.positions.clear()
    verdict = soak.analyse(log, PHONES, 1000)
    assert verdict["faults"][0]["recovered_s"] is None
    # With no recovery, the rest of the run counts as disturbed.
    assert verdict["chat"]["sent_outside_faults"] == 0
    assert not verdict["ok"]


def test_a_service_stopped_with_no_fault_running_is_a_crash() -> None:
    log = soak.Log()
    log.faults.append(("postgresql", 100))
    everyone_sees_everyone(log, 120)
    log.chats_sent = {"m": ("a", 300)}
    log.chats_got = [("b", "m"), ("c", "m")]
    log.stopped.append(("postgresql", 110))
    assert soak.analyse(log, PHONES, 400)["ok"]
    log.stopped.append(("cot_parser", 250))
    verdict = soak.analyse(log, PHONES, 400)
    assert verdict["stopped_outside_faults"] == [{"service": "cot_parser", "at_s": 250}]
    assert not verdict["ok"]


def test_no_fault_or_no_clean_chat_proves_nothing() -> None:
    log = soak.Log()
    assert not soak.analyse(log, PHONES, 100)["ok"]


def test_growth_projects_a_straight_line_to_the_exercise_day() -> None:
    samples = [
        {"at_s": 0, "db_bytes": 1000},
        {"at_s": 1800, "db_bytes": 1500},
    ]
    g = soak.growth(samples, hours=12)
    assert g["db_bytes"]["per_hour"] == 1000
    assert g["db_bytes"]["projected_12h"] == 13000
    assert soak.growth(samples[:1]) == {}


def test_faults_are_spread_with_a_quiet_start_and_end() -> None:
    times = soak.schedule(28, ("x", "y", "z"))
    assert times == [420, 840, 1260]
    assert len(soak.schedule(30)) == len(soak.FAULTS)


def test_a_fault_the_supervisor_could_not_restart_fails_even_if_traffic_resumed() -> (
    None
):
    log = soak.Log()
    log.faults.append(("rabbitmq", 100))
    everyone_sees_everyone(log, 120)
    log.chats_sent = {"m": ("a", 300)}
    log.chats_got = [("b", "m"), ("c", "m")]
    assert soak.analyse(log, PHONES, 400)["ok"]
    log.restart_failed.add("rabbitmq")
    verdict = soak.analyse(log, PHONES, 400)
    assert verdict["faults"][0]["restarted"] is False
    assert not verdict["ok"]


def test_an_unrecovered_fault_names_the_pairs_that_never_met_again() -> None:
    log = soak.Log()
    log.faults.append(("eud_handler", 100))
    log.positions += [("a", "b", 120), ("b", "a", 120)]
    fault = soak.analyse(log, PHONES, 400)["faults"][0]
    assert fault["unseen_pairs"] == ["a<-c", "b<-c", "c<-a", "c<-b"]


def test_cut_phones_recover_only_on_their_new_connections() -> None:
    log = soak.Log()
    log.faults.append(("phones", 100))
    everyone_sees_everyone(log, 100.2)  # still on the old connections
    assert soak.recovery(log, PHONES, 100, soak.settle_s("phones")) is None
    everyone_sees_everyone(log, 100 + soak.RECONNECT_S + 3)
    took = soak.recovery(log, PHONES, 100, soak.settle_s("phones"))
    assert took == soak.RECONNECT_S + 3
    assert soak.settle_s("eud_handler") == soak.settle_s("phones")
    assert soak.settle_s("cot_parser") == 0
