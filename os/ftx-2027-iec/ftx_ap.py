#!/usr/bin/env python3
"""The access point's password: whether one is set, setting it, following it.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). The Program Owner's flow
(2026-12-18): a new node's access point comes up open; whoever provisions it
joins and sets the access point's password, and setup goes on over the locked
Wi-Fi. A node that has a password has been provisioned. The administrator can
change the password later on the host's setup page.

Open is allowed only in setup mode: the renderer refuses a configuration with
no password anywhere else (ftx_render.py, _check_secrets).

Usage, as root:
  ftx_ap.py pull      on an access node (ftx-ap-sync.timer): take the host's
                      password if it changed, so phones keep roaming

The setup page asks the root step (ftx_setup.py apply) to call set_password().
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftx_render  # noqa: E402
from ftx_durable import publish_record, sync_directory  # noqa: E402

CONF = Path("/etc/fml-ftx")
#: Present while the access point is open. Holds nothing, so the unprivileged
#: setup page can look for it without being able to read the password.
AP_OPEN = "ap-open"
#: Present while a password change has started and not finished.
AP_CHANGING = "ap-password.changing"
#: The same two limits hostapd.conf gives for wpa_passphrase: "ASCII passphrase
#: (8..63 characters)". 12 is this project's floor for a typed password
#: (ftx_setup.MIN_ADMIN_PASSWORD): WPA2 can be guessed offline.
MIN_PASSWORD = 12
MAX_PASSWORD = 63
HOSTAPD_CONF = "etc/hostapd/ftx.conf"
#: Time for the page that confirms the change to reach the phone, which loses
#: the Wi-Fi when hostapd restarts.
RESTART_DELAY_S = 3
FETCH_TIMEOUT_S = 10


class PasswordError(Exception):
    """A password or a change refused; the text is shown to the person."""


def check_password(password: str, again: str | None = None) -> str:
    """Return the password if the access point can use it."""
    if again is not None and password != again:
        raise PasswordError("the two Wi-Fi passwords do not match")
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise PasswordError(
            f"the Wi-Fi password must be {MIN_PASSWORD} to {MAX_PASSWORD} characters"
        )
    # Printable ASCII is what WPA2 takes; it also keeps a line break from
    # adding a line to hostapd's file. Edge spaces are lost in secrets.env.
    if not all(" " <= c <= "~" for c in password) or password != password.strip():
        raise PasswordError(
            "the Wi-Fi password takes plain letters, digits and symbols, with no "
            "space at either end"
        )
    return password


def read_env(path: Path) -> dict[str, str]:
    """KEY=VALUE lines as a dict; empty if the file is not there."""
    if not path.exists():
        return {}
    pairs = (line.partition("=") for line in path.read_text("utf-8").splitlines())
    return {k.strip(): v.strip() for k, sep, v in pairs if sep}


def replace_file(path: Path, text: str, mode: int = 0o600) -> None:
    """Replace a secret file in one durable step, keeping its owner and mode."""
    old = path.stat() if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            if old:
                os.fchown(f.fileno(), old.st_uid, old.st_gid)
            os.fchmod(f.fileno(), old.st_mode & 0o777 if old else mode)
            os.fsync(f.fileno())
        Path(name).replace(path)
    finally:
        Path(name).unlink(missing_ok=True)
    sync_directory(path.parent)


def set_password(
    conf: Path,
    password: str,
    out_root: Path = Path("/"),
    run: Callable[..., object] = subprocess.run,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """As root: make this the access point's password and restart it.

    The open marker goes last, so a cut in the middle leaves a node that still
    asks for a password, never one that is open and says it is provisioned.
    """
    check_password(password)
    # Removed only when the access point runs with it: a change that stops half
    # way is tried again at the next check (pull), not taken as done.
    publish_record(conf / AP_CHANGING, "")
    secrets = conf / "secrets.env"
    values = {k: v for k, v in read_env(secrets).items() if k != "SETUP_OPEN_AP"}
    values = {**values, "WIFI_PSK": password}
    replace_file(secrets, "".join(f"{k}={v}\n" for k, v in values.items()))
    shared = conf / "join-secrets.env"
    if shared.exists():  # the host: what joining nodes and ftx-ap-sync receive
        kept = {**read_env(shared), "WIFI_PSK": password}
        replace_file(shared, "".join(f"{k}={v}\n" for k, v in kept.items()))
    deployment = yaml.safe_load((conf / "deployment.yml").read_text())
    node = yaml.safe_load((conf / "node.yml").read_text())
    tmp = Path(tempfile.mkdtemp())
    try:
        ftx_render.render(deployment, node, values, tmp)
        replace_file(out_root / HOSTAPD_CONF, (tmp / HOSTAPD_CONF).read_text("utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    (conf / AP_OPEN).unlink(missing_ok=True)
    sync_directory(conf)
    sleep(RESTART_DELAY_S)
    # systemctl(1), try-restart: "does nothing if units are not running", so a
    # laboratory node with no access point is left alone.
    run(["/usr/bin/systemctl", "try-restart", "ftx-hostapd.service"], check=True)
    (conf / AP_CHANGING).unlink()
    sync_directory(conf)


def apply_request(conf: Path, password: str, setup_marker: str) -> None:
    """Set the password the setup page asked for, or refuse.

    In setup mode nobody has signed in, so only a node with no password takes
    one: the second person on an open access point cannot replace the first's.
    """
    if (conf / setup_marker).exists() and not (conf / AP_OPEN).exists():
        raise PasswordError("this node already has a Wi-Fi password")
    set_password(conf, password)


# --- the other nodes follow the host ---------------------------------------------


def node_token(nodes_key: str) -> str:
    """Return what a node shows the host to read the password.

    Derived, so the nodes' key itself (heartbeats, B-26) is never sent.
    """
    key = base64.b64decode(nodes_key)
    if len(key) < 16:
        raise ValueError("no NODES_KEY: rejoin from the host")
    return hmac.new(key, b"ftx-ap-password", hashlib.sha256).hexdigest()


def serve(conf: Path, token: str) -> str | None:
    """On the host: the password for a node with the right token, or None."""
    shared = read_env(conf / "join-secrets.env")
    if not shared.get("NODES_KEY") or not shared.get("WIFI_PSK"):
        return None
    expected = node_token(shared["NODES_KEY"])
    if not hmac.compare_digest(token.encode(), expected.encode()):
        return None
    return shared["WIFI_PSK"]


def fetch_from_host(conf: Path, token: str) -> str:
    """Ask the host over HTTPS, trusting only the host's own CA."""
    from ftx_replica import host_context
    from ftx_setup import host_opener

    domain = yaml.safe_load((conf / "deployment.yml").read_text())["domain"]
    req = urllib.request.Request(f"https://ots.{domain}/setup/node/ap-password")
    req.add_unredirected_header("Authorization", f"Bearer {token}")
    with host_opener(host_context(conf)).open(req, timeout=FETCH_TIMEOUT_S) as r:
        return str(json.loads(r.read())["password"])


def pull(
    conf: Path,
    fetch: Callable[[Path, str], str] = fetch_from_host,
    apply: Callable[[Path, str], None] = set_password,
) -> bool:
    """On an access node: take the host's password; True if it changed."""
    node = yaml.safe_load((conf / "node.yml").read_text())
    if node.get("role") == "authority":
        return False
    secrets = read_env(conf / "secrets.env")
    password = fetch(conf, node_token(secrets.get("NODES_KEY", "")))
    unfinished = (conf / AP_CHANGING).exists()
    if password == secrets.get("WIFI_PSK") and not unfinished:
        return False
    apply(conf, check_password(password))
    return True


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["pull"])
    p.add_argument("--conf", type=Path, default=CONF)
    a = p.parse_args(argv)
    try:
        changed = pull(a.conf)
    except (OSError, ValueError, KeyError, PasswordError) as e:
        # The host may simply be out of reach; the old password keeps working.
        print(f"Wi-Fi password not checked with the host: {e}", file=sys.stderr)
        return 0
    except subprocess.CalledProcessError as e:
        print(f"Wi-Fi password not applied, retrying: {e}", file=sys.stderr)
        return 1
    if changed:
        print("Wi-Fi password changed to the host's")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
