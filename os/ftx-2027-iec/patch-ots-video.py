"""List the MULE's live camera in every TAK app's video list (B-51).

OpenTAKServer 1.8.4 lists the videos in its database. The live camera is not one of
those: it is there while the administrator has video on (ftx_video.py), and a host
that takes over must list it too. So it is added as the list is made. The app gets the
name it used for this server, and plays HLS from the portal: iTAK 2.12.3 (a real
iPhone), WinTAK 5.8.0.147 and ATAK 5.5.1.8 (an emulator) did so on 2026-12-29.

The list holds the live camera and nothing else (Program Owner, 2026-12-30: "The TAK
video list holds live cameras only"). On 2026-12-30 test clips stood in iTAK's list
beside the live camera, and looked live. The database's entries are whatever a TAK app
or a test once added, and nothing says whether one is live, so none is listed.
Recordings are never in the database (ftx_recordings.py).
"""

from __future__ import annotations

import sys
from importlib.metadata import version
from pathlib import Path

NAME = "blueprints/marti_api/video_marti_api.py"
OLD = """                videos = db.session.execute(db.select(VideoStream)).scalars()
                videoconnections = Element("videoConnections")
"""
NEW = """                # FTX: the live camera only. Old clips never look live.
                videos = ftx_live_camera()
                videoconnections = Element("videoConnections")
"""
#: What the patch of 2026-12-29 put there. An update finds it and changes it.
EARLIER = """                videos = [
                    *db.session.execute(db.select(VideoStream)).scalars(),
                    *ftx_live_camera(),
                ]
                videoconnections = Element("videoConnections")
"""
# The newer list, as JSON. ATAK 5.5.1.8 and iTAK 2.12.3 ask for the one above; which
# one WinTAK asks for is not known, so the camera is in both.
OLD_JSON = """    videos = db.session.execute(db.select(VideoStream)).scalars()

    video_connections = {"videoConnections": []}
"""
NEW_JSON = """    # FTX: the live camera only. Old clips never look live.
    videos = ftx_live_camera()

    video_connections = {"videoConnections": []}
"""
EARLIER_JSON = """    videos = [
        *db.session.execute(db.select(VideoStream)).scalars(),
        *ftx_live_camera(),
    ]

    video_connections = {"videoConnections": []}
"""
MARKER = """

# FTX: the live camera (ftx_video.py), while the administrator has it on.
def ftx_live_camera(setting="/etc/fml-ftx/video.json"):
    from types import SimpleNamespace

    try:
        with open(setting, encoding="utf-8") as file:
            if json.load(file) != {"on": True}:
                return []
    except (OSError, ValueError):
        return []
    feed = (
        "<feed><protocol>http</protocol><alias>Live camera</alias>"
        "<uid>fml-live-camera</uid><address>mule</address><port>80</port>"
        "<roverPort>-1</roverPort>"
        "<ignoreEmbeddedKLV>false</ignoreEmbeddedKLV><preferredMacAddress/>"
        "<preferredInterfaceAddress/><path>/live/index.m3u8</path>"
        "<buffer>-1</buffer><timeout>12000</timeout><rtspReliable>0</rtspReliable></feed>"
    )

    def to_marti_json(_user):
        name = {"alias": "Live camera", "uuid": "b1f5e0c6-51aa-4b5e-9d0e-6c1b7e3f0b51"}
        shown = {"active": True, "thumbnail": "", "classification": ""}
        url = f"http://{urlparse(request.url_root).hostname}/live/index.m3u8"
        # The fields and their text form are VideoStream.to_marti_json's.
        feed = {
            **name, **shown, "url": url, "source": url, "order": 0, "macAddress": "",
            "roverPort": "-1", "ignoreEmbeddedKLV": "False", "networkTimeout": "12000",
            "bufferTime": "-1", "rtspReliable": "0", "latitude": "", "longitude": "",
            "fov": "", "heading": "", "range": "", "width": 0, "height": 0,
            "bitrate": 0,
        }
        return {**name, **shown, "feeds": [feed]}

    return [SimpleNamespace(xml=feed, to_marti_json=to_marti_json)]
"""


def patch(source: str) -> str:
    """Add the entry once; refuse a file that is not the pinned one."""
    if MARKER in source:
        # Patched before: by this patch, or by the one that also kept the database's.
        source = source.replace(EARLIER, NEW).replace(EARLIER_JSON, NEW_JSON)
        if source.count(NEW) != 1 or source.count(NEW_JSON) != 1:
            raise ValueError("patched OTS video source differs")
        return source
    needs = "\nimport json\n", "\nfrom urllib.parse import urlparse\n", " request\n"
    if (
        source.count(OLD) != 1
        or source.count(OLD_JSON) != 1
        or any(line not in "\n" + source for line in needs)
    ):
        raise ValueError("pinned OTS video source differs")
    source = source.replace(OLD, NEW).replace(OLD_JSON, NEW_JSON)
    return source.rstrip() + "\n" + MARKER


def main() -> None:
    """Patch the installed, version-checked file."""
    if len(sys.argv) != 2 or version("opentakserver") != "1.8.4":
        raise SystemExit("requires the pinned OTS 1.8.4 installation")
    path = Path(sys.argv[1]) / NAME
    source = patch(path.read_text("utf-8"))
    compile(source, str(path), "exec")
    path.write_text(source, "utf-8")


if __name__ == "__main__":
    main()
