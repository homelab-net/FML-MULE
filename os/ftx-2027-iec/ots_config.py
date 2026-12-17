#!/usr/bin/env python3
"""Set the few OpenTAKServer options the FTX 2027 offline deployment needs.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Edits the config.yml that
``flask ots generate-config`` wrote, in place, and changes nothing else. Each
option is named with the reason, from OpenTAKServer 1.8.4's defaultconfig.py.

Usage: ots_config.py /var/lib/ots/config.yml
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

#: option -> (value, why)
SETTINGS = {
    # OTS 1.8.4 app.py: 'if app.config.get("OTS_ENABLE_EMAIL"):' sets
    # '"SECURITY_REGISTERABLE": True,'. Default False (defaultconfig.py).
    # Omitting this override preserves an enabled value on reconfiguration.
    "OTS_ENABLE_EMAIL": (False, "administrator-issued exercise accounts only"),
    # Default True: adds about 35 internet map sources to every enrollment
    # package. Offline they draw nothing and hide the local one.
    "OTS_PROFILE_MAP_SOURCES": (False, "internet map sources are useless offline"),
    # Default True: the plugin manager reads an internet plugin repository.
    "OTS_ENABLE_PLUGINS": (False, "no internet; nothing to fetch"),
    # Default True: MediaMTX video is not installed on this node.
    "OTS_MEDIAMTX_ENABLE": (False, "MediaMTX is not installed"),
    # Default False, and kept False: LoRa goes through the FTX gateway, and
    # OTS's own Meshtastic path garbles uncompressed TAKPackets
    # (docs/evidence/TBR-NET-02/2026-10-23-opentakserver-meshtastic-option-1-trial.md).
    "OTS_ENABLE_MESHTASTIC": (False, "the FTX LoRa gateway carries LoRa"),
    # Default True: the plain-TCP CoT port 8088 accepted any client on the Wi-Fi
    # with no certificate (FTX verification, 2026-12-13). Enrollment is the
    # only way in.
    "OTS_ENABLE_TCP_STREAMING_PORT": (False, "no unauthenticated CoT port"),
    # Flask-Security-Too 5.8.3 defaults this True, and changeable.py sends the
    # notice inside the password change request:
    #   "if cv("SEND_PASSWORD_CHANGE_EMAIL"):
    #        send_mail(subject, user.email, "change_notice", user=user)"
    # OTS 1.8.4 leaves MAIL_SERVER at smtp.gmail.com, so with no internet the
    # lookup fails and /api/password/change answers 500 after it has already
    # saved the new password (lab, 2026-12-14). The wizard's host page and the
    # OTS admin page both change passwords offline.
    "SECURITY_SEND_PASSWORD_CHANGE_EMAIL": (False, "no mail server on the node"),
    # Default 127.0.0.1, kept: only nginx reaches the API.
    "OTS_LISTENER_ADDRESS": ("127.0.0.1", "nginx is the only front end"),
}


def apply(path: Path) -> dict[str, object]:
    """Rewrite config.yml with SETTINGS applied; return the resulting mapping."""
    conf = yaml.safe_load(path.read_text("utf-8")) or {}
    if not isinstance(conf, dict):
        raise SystemExit(f"{path}: not a mapping")
    for key, (value, _why) in SETTINGS.items():
        conf[key] = value
    path.write_text(yaml.safe_dump(conf), "utf-8")
    return conf


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    apply(Path(sys.argv[1]))
