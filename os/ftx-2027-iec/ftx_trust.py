#!/usr/bin/env python3
"""Make the file that lets a new ATAK trust this MULE. Experimental, FTX 2027.

ATAK opens links such as ``tak://com.atakmap.app/import?url=...`` and fetches the
file itself. A new ATAK refuses the person's own file that way, because it does not
know this MULE's certificate authority ("Trust anchor for certification path not
found"). So the file here goes first, over plain HTTP. It holds the authority's public
certificate and nothing else: no key, no name and no password of this server's.

Found on ATAK 5.5.1.8, Android 15 emulator, 2026-12-27 (``SIMULATED``):

- ATAK loads an authority when it comes with a server's entry, so the package has one,
  switched off. The person's own file replaces it.
- ATAK finds the certificate only if it has a name inside the file (``-caname``).

    ftx_trust.py CA.pem ots.ftx.lan mule.zip
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import urllib.parse
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

#: The file's name under the web root. It is on the host's own http address.
NAME = "mule.zip"
#: ATAK wants one on the file. It protects nothing: a public certificate is inside.
PASSWORD = "atakatak"  # noqa: S105
CERTIFICATE = "mule-ca.p12"
TAK_PORT = 8089


def link(url: str) -> str:
    """Return the link that makes ATAK fetch and import this file."""
    return "tak://com.atakmap.app/import?url=" + urllib.parse.quote(url, safe="")


def store(authority: Path) -> bytes:
    """Return the public certificate in the form ATAK reads.

    3DES and SHA-1 because older Android versions read nothing newer. openssl reads
    only the certificate from the file, never a key (``-nokeys``).
    """
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / CERTIFICATE
        command = ["openssl", "pkcs12", "-export", "-nokeys", "-in", str(authority)]
        command += ["-caname", "MULE", "-certpbe", "PBE-SHA1-3DES", "-macalg", "sha1"]
        command += ["-passout", f"pass:{PASSWORD}", "-out", str(out)]
        subprocess.run(  # noqa: S603
            command,
            check=True,
            capture_output=True,
        )
        return out.read_bytes()


def package(certificate: bytes, host: str) -> bytes:
    """Return the package: the certificate, and a switched-off entry that names it."""
    entries = "".join(
        f'<entry key="{key}" class="class java.lang.{kind}">{escape(value)}</entry>'
        for key, kind, value in (
            ("count", "Integer", "1"),
            ("description0", "String", "MULE"),
            ("enabled0", "Boolean", "false"),
            ("connectString0", "String", f"{host}:{TAK_PORT}:ssl"),
            ("caLocation0", "String", f"cert/{CERTIFICATE}"),
            ("caPassword0", "String", PASSWORD),
        )
    )
    settings = (
        "<?xml version='1.0' encoding='utf-8'?>\n<preferences>"
        f'<preference version="1" name="cot_streams">{entries}</preference>'
        "</preferences>"
    )
    # The same certificate keeps its package's identity, so ATAK holds one copy.
    identity = uuid.uuid5(uuid.NAMESPACE_DNS, host)
    # In this order: the settings name a file that has to be there already.
    listed = "".join(
        f'<Content ignore="false" zipEntry="mule/{name}"/>'
        for name in (CERTIFICATE, "mule.pref")
    )
    manifest = (
        '<MissionPackageManifest version="2"><Configuration>'
        f'<Parameter name="uid" value="{identity}"/>'
        '<Parameter name="name" value="MULE certificate"/>'
        '<Parameter name="onReceiveDelete" value="true"/></Configuration>'
        f"<Contents>{listed}</Contents></MissionPackageManifest>"
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as made:
        made.writestr(f"mule/{CERTIFICATE}", certificate)
        made.writestr("mule/mule.pref", settings)
        made.writestr("MANIFEST/manifest.xml", manifest)
    return out.getvalue()


def main(argv: list[str]) -> int:
    """Write the package where the web server reads it."""
    if len(argv) != 3:
        print("usage: ftx_trust.py CA.pem HOST OUT.zip", file=sys.stderr)
        return 2
    authority, host, out = Path(argv[0]), argv[1], Path(argv[2])
    try:
        made = package(store(authority), host)
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"ftx-trust: the file for ATAK was not made: {e}", file=sys.stderr)
        return 1
    partial = out.with_name(f".{out.name}.new")
    partial.write_bytes(made)
    partial.chmod(0o644)
    os.replace(partial, out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
