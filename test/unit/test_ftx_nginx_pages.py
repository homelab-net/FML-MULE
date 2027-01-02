"""Run the rendered nginx configuration and ask it for every OpenTAKServer page.

FINAL-SPRINT.md, part 2: participants never see OpenTAKServer's own pages, and the
administrator keeps them. This starts the real nginx on loopback with the files
ftx_render.py writes for the example host, changed only where a test machine
differs from a node (ports, paths, a throwaway certificate), and asks for each page
of OpenTAKServer-UI at the pinned commit (src/routes.tsx) as a participant's
browser and as the administrator's. It also checks what nginx writes for the steps
page (ftx-seen.log). Skipped where nginx or openssl is not installed.
"""

from __future__ import annotations

import http.client
import importlib.util
import os
import re
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
EX = FTX / "examples"

pytestmark = pytest.mark.skipif(
    not (shutil.which("nginx") or Path("/usr/sbin/nginx").exists())
    or not shutil.which("openssl"),
    reason="needs nginx and openssl",
)

#: OpenTAKServer-UI's own pages at the pinned commit (patch-ots-map.mjs,
#: upstreamCommit), src/routes.tsx and src/App.tsx, but the map.
OTS_PAGES = (
    "/login",
    "/404",
    "/dashboard",
    "/euds",
    "/alerts",
    "/casevac",
    "/data_packages",
    "/users",
    "/tfa_setup",
    "/reset",
    "/jobs",
    "/meshtastic",
    "/plugin_updates",
    "/device_profiles",
    "/missions",
    "/groups",
    "/eud_stats",
    "/plugin",
    "/server_plugin_manager",
    "/link_account",
    "/profile/",
    "/profile/alpha",
    "/federation",
    "/index.html",
)
VIDEO_PAGES = ("/video_streams", "/video_recordings")
UI = b"<!doctype html><title>OpenTAKServer</title>"
MENU = b'<script src="/map-menu.js" defer></script>'
ADMIN = "ftxots=1"


def _render(out: Path) -> None:
    """Write the example host's files, as install.sh has ftx_render.py do."""
    spec = importlib.util.spec_from_file_location("ftx_render", FTX / "ftx_render.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ftx_render"] = mod
    spec.loader.exec_module(mod)
    mod.render(
        yaml.safe_load((EX / "deployment.yml").read_text("utf-8")),
        yaml.safe_load((EX / "nodes" / "mule-a.yml").read_text("utf-8")),
        {"WIFI_PSK": "example-only-passphrase"},
        out,
    )


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Nginx:
    """The rendered host's nginx on loopback, with its files in one folder."""

    def __init__(self, tmp: Path) -> None:
        """Render, adapt the paths and ports, and start it."""
        out = tmp / "root"
        _render(out)
        self.tmp, self.https, self.http = tmp, _free_port(), _free_port()
        self.setup_mode = tmp / "setup-mode"
        self.seen = tmp / "ftx-seen.log"
        self.web_here = tmp / "web-here"
        ui, www = tmp / "ui", tmp / "www"
        for d in (ui, www, tmp / "cache", tmp / "logs"):
            d.mkdir()
        (ui / "index.html").write_bytes(UI)
        (ui / "assets").mkdir()
        (ui / "assets" / "app.js").write_text("// the built map")
        (www / "join.html").write_text("ours: join")
        (www / "index.html").write_text("ours: this node")
        (tmp / "blocked.map").write_text("")
        subprocess.run(  # noqa: S603 (a throwaway certificate for loopback)
            [
                str(shutil.which("openssl")),
                "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=ots.ftx.lan",
                "-keyout", str(tmp / "key.pem"), "-out", str(tmp / "cert.pem"),
            ],
            check=True,
            capture_output=True,
        )  # fmt: skip
        ots = (out / "etc/nginx/sites-available/ftx-ots").read_text("utf-8")
        portal = (out / "etc/nginx/sites-available/ftx-portal").read_text("utf-8")
        snippet = out / "etc/nginx/snippets/ftx-map-service.conf"
        # Only the participants' web port: 8443 and 8446 need the TAK server's CA.
        ots = ots[: ots.index("# 8443:")]
        swaps = {
            "listen 443 ssl;": f"listen 127.0.0.1:{self.https} ssl;",
            "include /etc/nginx/snippets/ftx-browser-tls.conf;": (
                f"ssl_certificate {tmp}/cert.pem; ssl_certificate_key {tmp}/key.pem;"
            ),
            "include /etc/fml-ftx/blocked-users.map;": f"include {tmp}/blocked.map;",
            "include /etc/nginx/snippets/ftx-map-service.conf;": f"include {snippet};",
            "/var/www/html/opentakserver": str(ui),
            "/var/lib/fml-ftx/www": str(www),
            "/etc/fml-ftx/setup-mode": str(self.setup_mode),
            "/run/fml-ftx/web-here": str(self.web_here),
            "/var/lib/nginx/ftx-tiles": str(tmp / "cache"),
            "/var/log/nginx/ftx-seen.log": str(self.seen),
            # This machine may have less free than the node keeps for tiles.
            "min_free=2g": "min_free=1m",
        }
        for old, new in swaps.items():
            ots, portal = ots.replace(old, new), portal.replace(old, new)
        portal = re.sub(r"listen [0-9.]+:80( default_server)?;", "", portal)
        # The map files' listener is on every address; here, a free port on
        # loopback, since a runner that is not root cannot bind port 80.
        self.maps = _free_port()
        portal = portal.replace("listen 80;", f"listen 127.0.0.1:{self.maps};")
        assert not re.search(r"listen (\S+:)?(80|443)\b", portal + ots), (
            "a listener the test did not move to loopback"
        )
        # The participant portal on one port, the default server, as on a node.
        portal = portal.replace(
            "server_name go.", f"listen 127.0.0.1:{self.http} default_server;\n"
            "    server_name go.", 1,
        )  # fmt: skip
        conf = tmp / "nginx.conf"
        conf.write_text(
            # As root, workers would run as nobody, who cannot read the test's folder.
            ("user root;\n" if os.geteuid() == 0 else "")
            + f"daemon off;\npid {tmp}/nginx.pid;\nerror_log {tmp}/logs/error.log;\n"
            "events {}\nhttp {\n"
            # As Debian's nginx.conf: every request in one log, at this level.
            f"access_log {tmp}/logs/access.log;\n"
            # The node listens on 443, which a redirect leaves out.
            "port_in_redirect off;\n"
            + "".join(
                f"{k}_temp_path {tmp}/{k};\n"
                for k in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi")
            )
            + f"{portal}\n{ots}\n}}\n"
        )
        nginx = shutil.which("nginx") or "/usr/sbin/nginx"
        check = subprocess.run(  # noqa: S603 (our own configuration)
            [
                nginx,
                "-t",
                "-e",
                str(tmp / "logs/error.log"),
                "-p",
                str(tmp),
                "-c",
                str(conf),
            ],
            capture_output=True,
            text=True,
        )
        assert check.returncode == 0, check.stderr
        self.proc = subprocess.Popen(  # noqa: S603
            [nginx, "-e", str(tmp / "logs/error.log"), "-p", str(tmp), "-c", str(conf)],
            stderr=subprocess.PIPE,
        )
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", self.https), 0.1):
                    break
            except OSError:
                time.sleep(0.05)

    def get(
        self,
        path: str,
        cookie: str = "",
        host: str = "ots.ftx.lan",
        secure: bool = True,
    ) -> tuple[int, str, bytes]:
        """Return (status, where it sends the browser, body)."""
        if secure:
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            c: http.client.HTTPConnection = http.client.HTTPSConnection(
                "127.0.0.1", self.https, timeout=5, context=context
            )
        else:
            c = http.client.HTTPConnection("127.0.0.1", self.http, timeout=5)
        headers = {"Host": host, **({"Cookie": cookie} if cookie else {})}
        c.request("GET", path, headers=headers)
        r = c.getresponse()
        return r.status, r.getheader("Location") or "", r.read()

    def stop(self) -> None:
        """Stop it; a graceful stop writes out what the logs hold in memory."""
        self.proc.send_signal(signal.SIGQUIT)
        self.proc.wait(10)


@pytest.fixture
def nginx(tmp_path: Path) -> Iterator[Nginx]:
    running = Nginx(tmp_path)
    yield running
    if running.proc.poll() is None:
        running.stop()


def test_a_participant_is_sent_from_every_opentakserver_page_to_ours(
    nginx: Nginx,
) -> None:
    for page in OTS_PAGES:
        status, where, body = nginx.get(page)
        assert (status, where) == (302, "https://ots.ftx.lan/join/"), page
        assert UI not in body, page
    for page in VIDEO_PAGES:
        status, where, _ = nginx.get(page)
        assert (status, where) == (302, "https://ots.ftx.lan/map?participant=1"), page
    # The administrator's map is not a participant's either.
    assert nginx.get("/map")[:2] == (302, "https://ots.ftx.lan/map?participant=1")
    assert nginx.get("/map?x=1")[:2] == (302, "https://ots.ftx.lan/map?participant=1")
    # What participants use still answers: their map, its files, our pages.
    assert nginx.get("/map?participant=1")[::2] == (200, UI)
    assert nginx.get("/assets/app.js")[0] == 200
    assert nginx.get("/join.html")[::2] == (200, b"ours: join")


def test_mule_local_serves_everything_ots_does(nginx: Nginx) -> None:
    """One address for setup, the map and video (Program Owner, 2027-01-01)."""
    web = "mule.local"
    assert nginx.get("/join.html", host=web)[::2] == (200, b"ours: join")
    assert nginx.get("/map?participant=1", host=web)[0] == 200
    assert nginx.get("/dashboard", host=web)[:2] == (302, "https://mule.local/join/")
    assert nginx.get("/dashboard", ADMIN, host=web)[::2] == (200, UI)
    # Its start page is ftx_go.py's; without that service, still a page of ours.
    for name in (web, "ots.ftx.lan"):
        assert nginx.get("/", host=name)[:2] == (302, f"https://{name}/join.html")
        # The menu's two places that belong to the node whose Wi-Fi this is.
        places = (302, "http://go.ftx.lan/points/current/")
        assert nginx.get("/places", host=name)[:2] == places
        health = (302, "http://go.ftx.lan/index.html")
        assert nginx.get("/health", host=name)[:2] == health
    # Typed without https, and the menu on a page that came without it.
    for page, to in (
        ("/", "/"),
        ("/join.html", "/join.html"),
        ("/map?participant=1", "/map?participant=1"),
        ("/setup/", "/setup/"),
    ):
        got = nginx.get(page, host=web, secure=False)[:2]
        assert got == (302, f"https://mule.local{to}"), page
    # A phone that came by the other name may be one that cannot open .local.
    for page in ("/map", "/setup/"):
        where = nginx.get(page, host="go.ftx.lan", secure=False)[1]
        assert where.startswith("https://ots.ftx.lan/"), page
    nginx.setup_mode.touch()
    for page in ("/", "/join.html", "/no-page"):
        where = nginx.get(page, host=web, secure=False)[1]
        assert where in ("https://mule.local/setup/", "https://mule.local/join.html")
        assert nginx.get(page, host=web)[:2] == (302, "https://mule.local/setup/")


def test_only_the_map_page_gets_the_menu(nginx: Nginx) -> None:
    """OpenTAKServer's page has no menu of ours, so nginx adds one (map-menu.js)."""
    index = nginx.tmp / "ui" / "index.html"
    index.write_bytes(b"<html><body>map</body></html>")
    got = nginx.get("/map?participant=1")[2]
    assert got == b"<html><body>map" + MENU + b"</body></html>"
    assert MENU not in nginx.get("/dashboard", ADMIN)[2]
    (nginx.tmp / "www" / "map-menu.js").write_text("// menu")
    assert nginx.get("/map-menu.js")[::2] == (200, b"// menu")


#: OpenTAKServer-UI's router matches a path whatever its case, with more after it or
#: a slash (react-router: caseSensitive is false unless a route sets it), and any
#: other path is its not-found page. None is a file, so each came to location /.
OTHER_WAYS_IN = ("/Dashboard", "/USERS", "/dashboard/x", "/map/", "/Map", "/no-page")


def test_a_participant_gets_no_opentakserver_page_another_way(nginx: Nginx) -> None:
    """A participant signed in to the map could type any of these.

    location / hands them to /index.html, an internal redirect that the pages'
    location then sends to the join page.
    """
    for page in OTHER_WAYS_IN:
        status, where, body = nginx.get(page)
        assert (status, where) == (302, "https://ots.ftx.lan/join/"), page
        assert UI not in body, page
        assert nginx.get(page, ADMIN)[::2] == (200, UI), page
    # The map's own files are still files, for everyone.
    assert nginx.get("/assets/app.js")[::2] == (200, b"// the built map")


def test_the_administrator_keeps_every_opentakserver_page(nginx: Nginx) -> None:
    for page in (*OTS_PAGES, *VIDEO_PAGES, "/map", "/map?participant=1"):
        status, _, body = nginx.get(page, ADMIN)
        assert (status, body) == (200, UI), page
    # Another cookie of the same name's start is not the mark.
    assert nginx.get("/dashboard", "ftxots=0")[0] == 302
    assert nginx.get("/dashboard", "xftxots=1")[0] == 302


def test_a_node_in_setup_mode_sends_every_page_to_setup(nginx: Nginx) -> None:
    nginx.setup_mode.touch()
    for page in (*OTS_PAGES, *VIDEO_PAGES, "/map"):
        for cookie in ("", ADMIN):
            assert nginx.get(page, cookie)[:2] == (
                302,
                "https://ots.ftx.lan/setup/",
            ), page


def test_only_a_tak_app_s_map_and_layer_fetches_are_written_down(
    nginx: Nginx,
) -> None:
    """The steps page's map and layer checks (ftx_go.py reads this log)."""
    places = nginx.tmp / "www" / "points" / "current"
    places.mkdir(parents=True)
    (places / "1-hospitals.zip").write_bytes(b"PK")
    nginx.get("/tiles/aor-imagery/3/2/1", host="maps.ftx.lan", secure=False)
    nginx.get("/points/current/1-hospitals.zip", host="go.ftx.lan", secure=False)
    # A layer file that is not there was not taken.
    nginx.get("/points/current/places.zip", host="go.ftx.lan", secure=False)
    # The browser map's tiles and anything else are not.
    nginx.get("/tiles/aor-imagery/3/2/1")
    nginx.get("/points/current/", host="go.ftx.lan", secure=False)
    nginx.get("/index.html", host="maps.ftx.lan", secure=False)
    nginx.stop()
    assert nginx.seen.read_text().splitlines() == [
        "127.0.0.1 tiles",
        "127.0.0.1 layers",
    ]
    # The usual log still has every request.
    assert len((nginx.tmp / "logs" / "access.log").read_text().splitlines()) == 6


def test_mule_local_says_what_is_happening_while_the_host_is_away(
    nginx: Nginx,
) -> None:
    """The standby answers for the name then, and has none of the https pages.

    Nothing listens on 8092 here, so the page is the one that stands in for it.
    """

    def get(path: str, host: str = "mule.local") -> tuple[int, str, bytes]:
        return nginx.get(path, host=host, secure=False)

    assert get("/")[:2] == (302, "https://mule.local/")
    nginx.web_here.touch()
    for path in ("/", "/join.html", "/map?participant=1", "/setup/", "/setup"):
        assert get(path) == (200, "", b"ours: this node"), path
    # Only that name moved: the others lead where they always do.
    assert get("/map", host="go.ftx.lan")[:2] == (
        302,
        "https://ots.ftx.lan/map?participant=1",
    )
    nginx.web_here.unlink()
    assert get("/map")[:2] == (302, "https://mule.local/map?participant=1")


def test_the_status_address_opens_the_nodes_own_page(nginx: Nginx) -> None:
    """The cards print it without a path; it opened the join page (2027-01-01)."""
    status, where, _ = nginx.get("/", host="status.ftx.lan", secure=False)
    assert status == 302 and where.endswith("/index.html")
