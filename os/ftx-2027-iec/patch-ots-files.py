"""Let files and range lines reach everyone, in pinned OTS 1.8.4 (B-61).

install.sh runs this on OpenTAKServer's own files, after patch-ots-position.py.
Each change replaces text that must be there exactly once, so another version of
OpenTAKServer stops the installation instead of being half patched.
"""

from __future__ import annotations

import sys
from importlib.metadata import version
from pathlib import Path

Change = tuple[str, str]

#: cot_parser.py stores a range and bearing line, and only then passes it on. The
#: storing always failed (see UNITS), so no line reached anybody. As for a marker, a
#: line that cannot be stored now goes on: one with no range, for example.
LINES: tuple[Change, ...] = (
    (
        "                self.parse_rbline(event, uid, point_pk, cot_pk)\n",
        """                # FTX: pass a line on even if it cannot be stored.
                try:
                    self.parse_rbline(event, uid, point_pk, cot_pk)
                except Exception as e:
                    with self.context:
                        self.db.session.rollback()
                    self.logger.error("Failed to store R&B line: {}".format(e))
""",
    ),
)
#: RBLine.py: pygc's great_circle returns arrays of one number. The database refuses
#: them ("cannot adapt type 'ndarray'", virtual node, 2026-12-29), so no line was stored
#: or shown in the browser. A line that names no unit is in degrees, its own 0. And
#: the names of the units were looked up in a way that one line without them, or with
#: a number that is not in the list, would have failed the browser map for everyone.
UNITS: tuple[Change, ...] = (
    (
        "        if not int(self.bearing_units):\n",
        "        if not int(self.bearing_units or 0):  # FTX: often left out\n",
    ),
    (
        "        return great_circle(\n",
        "        end = great_circle(  # FTX: plain numbers, for the database\n",
    ),
    (
        "            longitude=start_point.longitude,\n        )\n",
        """            longitude=start_point.longitude,
        )
        return {k: float(min(end[k])) for k in ("latitude", "longitude")}
""",
    ),
    (
        "                self.range_unit_names[int(self.range_units)] "
        "if self.range_units else None\n",
        "                dict(enumerate(self.range_unit_names))"
        ".get(int(self.range_units or 0))\n",
    ),
    (
        "                self.bearing_unit_names[int(self.bearing_units)] "
        "if self.bearing else None\n",
        "                dict(enumerate(self.bearing_unit_names))"
        ".get(int(self.bearing_units or 0))\n",
    ),
    (
        '            "north_ref_name": self.north_ref_names[int(self.north_ref)] '
        "if self.north_ref else None,\n",
        '            "north_ref_name": dict(enumerate(self.north_ref_names))'
        ".get(int(self.north_ref or 0)),\n",
    ),
)
#: mission_marti_api.py keeps a file under the name it came with, so a second
#: image.jpg replaces the first, for whoever opens either. The download looks in
#: uploads/ for the file's hash before it looks for the name, and uploads/ is what
#: the standby copies (ftx_uploads.py); the missions/ folder is not.
MISSION_FILES: tuple[Change, ...] = (
    (
        "    os.makedirs(os.path.join(app.config.get("
        '"OTS_DATA_FOLDER"), "missions"), exist_ok=True)\n'
        '    with open(os.path.join(app.config.get("OTS_DATA_FOLDER"), "missions", '
        'file_name), "wb") as f:\n',
        """    # FTX: under its hash, so that two files with one name are both kept.
    ftx_stored = sha256.hexdigest() + os.path.splitext(file_name)[1]
    with open(os.path.join(app.config.get("UPLOAD_FOLDER"), ftx_stored), "wb") as f:
""",
    ),
)
#: data_package_marti_api.py: a name may be used once. A second package with it was
#: refused, the sender was told that it had arrived, and whoever opened it got "not
#: found". And a file sent on its own was packed in uploads/NAME.zip, where two
#: people sending one name at once wrote into each other's.
PACKAGES: tuple[Change, ...] = (
    (
        "        data_package.filename = filename\n",
        """        # FTX: a name already used by another file gets part of its hash.
        if db.session.execute(
            db.select(DataPackage).where(
                DataPackage.filename == filename, DataPackage.hash != sha256_hash
            )
        ).first():
            stem, ending = os.path.splitext(filename)
            filename = f"{stem}-{sha256_hash[:8]}{ending}"
        data_package.filename = filename
""",
    ),
    (
        """    zipf = zipfile.ZipFile(
        os.path.join(app.config.get("UPLOAD_FOLDER"), f"{filename}.zip"),
""",
        """    ftx_packing = os.path.join(  # FTX: a name of its own while it is packed
        app.config.get("UPLOAD_FOLDER"), f"packing-{uuid.uuid4()}.zip"
    )
    zipf = zipfile.ZipFile(
        ftx_packing,
""",
    ),
    (
        "    zip_file = open(os.path.join(app.config.get("
        '"UPLOAD_FOLDER"), f"{filename}.zip"), "rb")\n',
        '    zip_file = open(ftx_packing, "rb")\n',
    ),
    (
        """    os.rename(
        os.path.join(app.config.get("UPLOAD_FOLDER"), f"{filename}.zip"),
""",
        """    os.rename(
        ftx_packing,
""",
    ),
)
#: app.py: at its first start OpenTAKServer downloads 10 MB of marker pictures, with
#: no time limit, before it answers. On a fresh node with internet that download
#: stood still, so the setup page never opened (BB-195). install.sh fetches the file,
#: and a start only reads it; without it, markers have no picture.
ICONS: tuple[Change, ...] = (
    (
        """                r = requests.get(
                    "https://github.com/brian7704/OpenTAKServer-Installer/raw/master/iconsets.sqlite",
                    stream=True,
                )
                with open(
                    os.path.join(app.config.get("OTS_DATA_FOLDER"), "icons.sqlite"), "wb"
                ) as f:
                    f.write(r.content)
""",  # noqa: E501 - the pinned text
        "                # FTX: install.sh fetched the pictures; see ICONS.\n",
    ),
    (
        """                con = sqlite3.connect(
                    os.path.join(app.config.get("OTS_DATA_FOLDER"), "icons.sqlite")
                )
""",
        """                con = sqlite3.connect(
                    "file:/opt/fml-ftx/iconsets.sqlite?mode=ro", uri=True
                )
""",
    ),
)
#: What to change in which of OpenTAKServer's files.
CHANGES: dict[str, tuple[Change, ...]] = {
    "app.py": ICONS,
    "cot_parser/cot_parser.py": LINES,
    "models/RBLine.py": UNITS,
    "blueprints/marti_api/mission_marti_api.py": MISSION_FILES,
    "blueprints/marti_api/data_package_marti_api.py": PACKAGES,
}


def patch(source: str, changes: tuple[Change, ...]) -> str:
    """Make each change once; refuse a file that is not the pinned one."""
    for old, new in changes:
        if source.count(new) == 1:
            continue
        if source.count(old) != 1:
            raise ValueError("pinned OTS source differs: " + old.strip()[:60])
        source = source.replace(old, new)
    return source


def main() -> None:
    """Patch the installed, version-checked files: all of them or none."""
    if len(sys.argv) != 2 or version("opentakserver") != "1.8.4":
        raise SystemExit("requires the pinned OTS 1.8.4 installation")
    site = Path(sys.argv[1])
    done = {
        site / name: patch((site / name).read_text("utf-8"), changes)
        for name, changes in CHANGES.items()
    }
    for path, source in done.items():
        compile(source, str(path), "exec")
    for path, source in done.items():
        path.write_text(source, "utf-8")


if __name__ == "__main__":
    main()
