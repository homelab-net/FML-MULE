#!/usr/bin/env python3
"""Set the few OpenTAKServer options the FTX 2027 offline deployment needs.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Edits the config.yml that
``flask ots generate-config`` wrote, in place, and changes nothing else. Each
option is named with the reason, from OpenTAKServer 1.8.4's defaultconfig.py.

Usage: ots_config.py /var/lib/ots/config.yml [--certificate-days DAYS|none]

Without --certificate-days, certificates last OpenTAKServer's default: run so
before ``flask ots create-ca`` and the gateway's certificate, which keep it.
With it, run after them: the certificates OpenTAKServer issues from then on,
which are participants' enrollments, last that long (Program Owner,
2026-12-18). OpenTAKServer 1.8.4 uses one option for all of them:
certificate_authority.py passes OTS_CA_EXPIRATION_TIME as "-days" both to
"openssl req -new -sha256 -x509" for the CA and to "openssl x509 -sha256
-req" for each certificate, and certificate_enrollment_api.py records
"days=app.config.get("OTS_CA_EXPIRATION_TIME")".
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

#: OpenTAKServer 1.8.4 defaultconfig.py: ALLOWED_EXTENSIONS,
#: "zip,xml,txt,pdf,png,jpg,jpeg,gif,kml,kmz,p12,tif,sqlite".
OTS_FILE_TYPES = "zip,xml,txt,pdf,png,jpg,jpeg,gif,kml,kmz,p12,tif,sqlite".split(",")
#: What teams also send, and it refused: an iPhone's photos and videos, tracks,
#: map data, tables, documents and small maps (B-61). nginx-ots.conf keeps the limit
#: of 50 MB for each.
FTX_FILE_TYPES = "heic,mp4,mov,gpx,geojson,csv,docx,mbtiles".split(",")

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
    "ALLOWED_EXTENSIONS": (
        [*OTS_FILE_TYPES, *FTX_FILE_TYPES],
        "photos, videos, routes and documents from a phone",
    ),
    # The browser map's own chat and one-time location (ftx_browser_position.py),
    # asked for by the Program Owner on 2026-12-29. Absent means off.
    "FTX_BROWSER_GROUP_CHAT_ENABLED": (True, "chat on the browser map"),
    "FTX_BROWSER_HISTORY_ENABLED": (True, "a map just opened shows recent chat"),
    "FTX_BROWSER_POSITION_ENABLED": (True, "a person can share where they are"),
    # Default 127.0.0.1, kept: only nginx reaches the API.
    "OTS_LISTENER_ADDRESS": ("127.0.0.1", "nginx is the only front end"),
}


#: OpenTAKServer 1.8.4 defaultconfig.py: 'OTS_CA_EXPIRATION_TIME =
#: int(os.getenv("OTS_CA_EXPIRATION_TIME", 3650))'. The CA, the server and the
#: gateways keep it; a participant's certificate cannot outlast the CA anyway.
INFRASTRUCTURE_DAYS = 3650
#: The host page's choices (ftx_setup.CERT_LIFETIMES), in days.
PARTICIPANT_DAYS = {3, 7, 30, 90, 180, 365}


def certificate_days(value: object) -> int:
    """Return the days for a deployment's tak.certificate_days, or refuse."""
    if value in (None, "none"):
        return INFRASTRUCTURE_DAYS
    if type(value) is not int or value not in PARTICIPANT_DAYS:
        raise SystemExit(f"certificate lifetime {value!r} is not one the host offers")
    return value


def apply(path: Path, days: int = INFRASTRUCTURE_DAYS) -> dict[str, object]:
    """Rewrite config.yml with SETTINGS applied; return the resulting mapping."""
    conf = yaml.safe_load(path.read_text("utf-8")) or {}
    if not isinstance(conf, dict):
        raise SystemExit(f"{path}: not a mapping")
    for key, (value, _why) in SETTINGS.items():
        conf[key] = value
    conf["OTS_CA_EXPIRATION_TIME"] = days
    path.write_text(yaml.safe_dump(conf), "utf-8")
    return conf


if __name__ == "__main__":
    if len(sys.argv) == 2:
        apply(Path(sys.argv[1]))
    elif len(sys.argv) == 4 and sys.argv[2] == "--certificate-days":
        raw = sys.argv[3]
        apply(Path(sys.argv[1]), certificate_days(raw if raw == "none" else int(raw)))
    else:
        raise SystemExit(__doc__)
