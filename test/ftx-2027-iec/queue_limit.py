"""Check queue-limit.sh against the real broker (B-50). Run as root after install.sh.

EXPERIMENTAL TRACK. A queue with a phone's kind of name keeps the newest messages
up to the limit; the server's own queue is under no limit. Makes one queue of its
own and deletes it again.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "os" / "ftx-2027-iec" / "queue-limit.sh"
OTS_PYTHON = "/opt/fml-ftx/ots-venv/bin/python"
OVER = 25
#: Run by OpenTAKServer's own Python, which has pika. Prints how many messages
#: wait and which is the first.
FILL = """
import sys, pika
limit, over = int(sys.argv[1]), int(sys.argv[2])
broker = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
channel = broker.channel()
name = "ANDROID-limit-check"
channel.queue_declare(queue=name)
channel.confirm_delivery()
try:
    for number in range(limit + over):
        channel.basic_publish("", name, str(number))
    waiting = channel.queue_declare(queue=name, passive=True).method.message_count
    _, _, first = channel.basic_get(name, auto_ack=True)
    print(waiting, first.decode())
finally:
    channel.queue_delete(name)
    broker.close()
"""


def _out(*command: str) -> str:
    done = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603
    return done.stdout


def main() -> None:
    """Fill a queue past the limit and look at what is left."""
    limit = int(re.search(r"^MAX_WAITING=(\d+)$", SCRIPT.read_text(), re.M)[1])
    waiting, first = _out(OTS_PYTHON, "-c", FILL, str(limit), str(OVER)).split()
    if (int(waiting), int(first)) != (limit, OVER):
        raise SystemExit(f"{waiting} messages wait and the first is {first}")
    policies = dict(
        line.split("\t", 1)
        for line in _out(
            "rabbitmqctl", "-q", "list_queues", "name", "policy"
        ).splitlines()
        if "\t" in line
    )
    if policies.get("cot_parser", "").strip() == "ftx-waiting":
        raise SystemExit("the server's own queue is limited too")
    print(f"a phone's queue keeps its newest {limit} messages")


if __name__ == "__main__":
    main()
