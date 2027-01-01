"""Regression checks for the FTX smoke test's own failure reporting."""

from __future__ import annotations

import importlib.util
import ssl
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "lab_smoke", ROOT / "test" / "ftx-2027-iec" / "lab_smoke.py"
)
assert _spec is not None and _spec.loader is not None
smoke = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(smoke)


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, b"You have an account", False),
        (410, b"", True),
        (404, b"", False),
        (200, b"Try again", False),
        (403, b"You have an account", False),
    ],
)
def test_join_always_records_result(
    monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, expected: bool
) -> None:
    response = MagicMock()
    response.status = status
    response.read.return_value = body
    opener = MagicMock()
    if status >= 400:
        opener.open.side_effect = urllib.error.HTTPError(
            "https://example.invalid", status, "error", None, None
        )
    else:
        opener.open.return_value.__enter__.return_value = response
    monkeypatch.setattr(smoke, "server_context", ssl.create_default_context)
    monkeypatch.setattr(smoke.urllib.request, "build_opener", lambda *_: opener)

    results = smoke.Results()
    assert smoke.check_join("example.invalid", b"", results) is expected
    assert len(results.rows) == 1
    assert results.rows[0]["ok"] is expected
    assert results.ok is expected


def test_join_connection_error_records_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = MagicMock()
    opener.open.side_effect = urllib.error.URLError("offline")
    monkeypatch.setattr(smoke, "server_context", ssl.create_default_context)
    monkeypatch.setattr(smoke.urllib.request, "build_opener", lambda *_: opener)

    results = smoke.Results()
    assert not smoke.check_join("example.invalid", b"", results)
    assert len(results.rows) == 1
    assert not results.ok


def test_missing_maps_fail_instead_of_skipping(tmp_path: Path) -> None:
    (tmp_path / "not-a-map.txt").touch()
    results = smoke.Results()
    assert smoke.required_maps(tmp_path, results) == []
    assert not results.ok


def test_staged_maps_are_returned_for_content_checks(tmp_path: Path) -> None:
    maps = [tmp_path / "a.mbtiles", tmp_path / "b.mbtiles"]
    for path in reversed(maps):
        path.touch()
    results = smoke.Results()
    assert smoke.required_maps(tmp_path, results) == maps
    assert results.ok


def test_empty_result_cannot_pass() -> None:
    assert not smoke.Results().ok


def test_reader_retains_fragment_and_multiple_events() -> None:
    reader = smoke.EventReader(MagicMock())
    first = b'<event uid="first"></event>'
    second = b'<event uid="second"></event>'
    third = b'<event uid="third"></event>'
    assert reader.feed(first[:10]) == []
    events = reader.feed(first[10:] + second + third[:12])
    assert [event.get("uid") for event in events] == ["first", "second"]
    assert [event.get("uid") for event in reader.feed(third[12:])] == ["third"]
    assert reader.pending == b""


def test_reader_records_closed_stream() -> None:
    stream = MagicMock()
    stream.recv.side_effect = [b'<event uid="one"></event>', b""]
    reader = smoke.EventReader(stream)
    assert [event.get("uid") for event in reader.read(1)] == ["one"]
    assert reader.closed
    assert reader.read(1) == []
    assert stream.recv.call_count == 2


def test_chat_matching_uses_identity_and_retains_duplicates() -> None:
    reader = smoke.EventReader(MagicMock())
    first = smoke.geochat("sender", "SENDER", "same text", "first")
    second = smoke.geochat("sender", "SENDER", "same text", "second")
    events = reader.feed(first + second + first)
    assert smoke.matching_chat(events, "second") == [events[1]]
    assert smoke.matching_chat(events, "first") == [events[0], events[2]]
    assert smoke.matching_chat(events, "missing") == []


def test_enroll_clients_records_all_attempts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    api = MagicMock()
    api.post.side_effect = [(200, {}), (409, {}), (200, {})]
    cert, key = tmp_path / "client.pem", tmp_path / "client.key"
    enroll = MagicMock(side_effect=[(cert, key, 200), (Path(), Path(), 401)])
    monkeypatch.setattr(smoke, "enroll", enroll)
    results = smoke.Results()
    creds = smoke.enroll_clients(
        api, "example.invalid", ("one", "two", "three"), "run", tmp_path, results
    )
    assert creds == {"one": (cert, key)}
    assert [row["ok"] for row in results.rows] == [True, True, False, True, False]
    assert not results.ok
    assert [call.args[1] for call in enroll.call_args_list] == ["onerun", "threerun"]
    assert all(call.args[1]["roles"] == ["user"] for call in api.post.call_args_list)


@pytest.mark.parametrize(
    "profile",
    [
        None,
        {"username": "someone_else", "active": True, "roles": [{"name": "user"}]},
        {"username": "example", "active": False, "roles": [{"name": "user"}]},
        {"username": "example", "active": True, "roles": [{"name": "administrator"}]},
        {
            "username": "example",
            "active": True,
            "roles": [{"name": "user"}, {"name": "administrator"}],
        },
    ],
)
def test_participant_profile_rejects_wrong_identity_or_privilege(
    profile: object,
) -> None:
    assert not smoke.participant_role_ok(profile, "example")


def test_participant_profile_accepts_active_ordinary_account() -> None:
    profile = {"username": "example", "active": True, "roles": [{"name": "user"}]}
    assert smoke.participant_role_ok(profile, "example")


def test_web_access_records_unexpected_administrator_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = MagicMock()
    admin.base = "http://127.0.0.1:8081"
    participant = MagicMock()
    participant.login.return_value = True
    factory = MagicMock(side_effect=[MagicMock(), participant])
    monkeypatch.setattr(smoke.ots_bootstrap, "Api", factory)
    profile = {"username": "example", "active": True, "roles": [{"name": "user"}]}
    read = MagicMock(
        side_effect=[
            (401, None),
            (401, None),
            (403, None),
            (200, profile),
            (200, []),
            (200, []),
            (200, {"euds": [], "markers": [], "rb_lines": [], "casevacs": []}),
        ]
    )
    monkeypatch.setattr(smoke, "api_read", read)
    results = smoke.Results()
    smoke.check_web_access(admin, "example", "synthetic-password", results)
    assert len(results.rows) == 8
    assert not results.ok
    assert not results.rows[5]["ok"]
    assert results.rows[7]["ok"]


def test_revocation_records_live_session_access_and_restores_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = MagicMock()
    admin.post.return_value = (200, {"success": True})
    participant = MagicMock()
    participant.login.return_value = True
    fresh = MagicMock()
    fresh.login.return_value = False
    fresh.post.return_value = (401, {})
    restored = MagicMock()
    restored.login.return_value = True
    factory = MagicMock(side_effect=[participant, fresh, restored])
    monkeypatch.setattr(smoke.ots_bootstrap, "Api", factory)
    monkeypatch.setattr(smoke, "api_read", lambda *_: (200, {}))
    results = smoke.Results()
    smoke.check_account_revocation(admin, "example", "synthetic-password", results)
    assert len(results.rows) == 6
    assert not results.ok
    assert not results.rows[3]["ok"]
    assert [call.args[0] for call in admin.post.call_args_list] == [
        "/api/user/deactivate",
        "/api/user/activate",
    ]


@pytest.mark.parametrize("payload", [None, {}, {"euds": []}, {"euds": "invalid"}])
def test_map_state_rejects_incomplete_response(payload: object) -> None:
    assert not smoke.map_state_ok(payload)


@pytest.mark.parametrize(
    "status,denied",
    [
        (200, False),
        (401, True),
        (403, True),
        (404, False),
        (429, False),
        (500, False),
        (503, False),
    ],
)
def test_denied_login_distinguishes_service_failure(status: int, denied: bool) -> None:
    client = MagicMock()
    client.post.return_value = (status, {})
    assert smoke.login_denied(client, "example", "synthetic") is denied
    client.post.assert_called_once_with(
        "/api/login", {"username": "example", "password": "synthetic"}
    )


def test_revocation_cannot_pass_on_server_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = MagicMock()
    admin.post.return_value = (200, {"success": True})
    fresh = MagicMock()
    fresh.login.return_value = False
    fresh.post.return_value = (503, {})
    monkeypatch.setattr(
        smoke.ots_bootstrap,
        "Api",
        MagicMock(side_effect=[MagicMock(), fresh, MagicMock()]),
    )
    monkeypatch.setattr(smoke, "api_read", lambda *_: (403, {}))
    results = smoke.Results()
    smoke.check_account_revocation(admin, "example", "synthetic", results)
    assert not results.rows[2]["ok"]
    assert not results.ok


@pytest.mark.parametrize(
    "fields,expected",
    [
        ({"": [smoke.GENERIC_AUTHN_FAILED]}, True),
        ({"": ["Bad form"]}, False),
        ({"username": [smoke.GENERIC_AUTHN_FAILED]}, True),
        ({"email": [smoke.GENERIC_AUTHN_FAILED]}, True),
        ({"username": [smoke.DISABLED_ACCOUNT]}, True),
        ({"username": ["This field is required."]}, False),
        ({"email": ["Invalid email address."]}, False),
        ({"password": ["Too short."]}, False),
        ({"username": [smoke.GENERIC_AUTHN_FAILED, "This field is required."]}, False),
        ({"password": [smoke.GENERIC_AUTHN_FAILED], "email": ["Required"]}, False),
        ({"csrf_token": ["expired"]}, False),
        ({}, False),
        ({"username": []}, False),
    ],
)
def test_login_denial_requires_an_account_error(fields: dict, expected: bool) -> None:
    client = MagicMock()
    client.post.return_value = (400, {"response": {"field_errors": fields}})
    assert smoke.login_denied(client, "example", "synthetic") is expected


def test_marti_expiry_requires_leaf_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject a wrong chain or issuer-only failure as client expiry evidence."""
    import subprocess
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    import marti_smoke as marti

    now = datetime.now(UTC)
    issuer = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "example-root")])
    device = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "example-phone")])
    root = Ed25519PrivateKey.generate()
    pem = serialization.Encoding.PEM
    for is_ca, dest in ((True, "root"), (False, "client")):
        subject = issuer if is_ca else device
        key = root if is_ca else Ed25519PrivateKey.generate()
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(
                x509.BasicConstraints(ca=is_ca, path_length=None), critical=True
            )
            .sign(root, None)
        )
        (tmp_path / dest).write_bytes(cert.public_bytes(pem))
    monkeypatch.setattr(marti.smoke, "CA", tmp_path / "root")
    marti.verify_expiry(tmp_path / "client")
    for result in (
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess(
            [], 2, "", "error 10 at 1 depth lookup: certificate has expired"
        ),
        subprocess.CompletedProcess(
            [],
            2,
            "",
            "error 20 at 0 depth lookup: unable to get local issuer certificate",
        ),
    ):
        calls = MagicMock(
            side_effect=[subprocess.CompletedProcess([], 0, "", ""), result]
        )
        monkeypatch.setattr(marti.subprocess, "run", calls)
        with pytest.raises(RuntimeError):
            marti.verify_expiry(tmp_path / "client")


def test_marti_denial_requires_each_old_certificate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    import marti_smoke as marti

    pairs = [(Path("first"), Path("key-a")), (Path("second"), Path("key-b"))]
    with pytest.raises(RuntimeError):
        marti.require_denial("example.invalid", [])
    denied = MagicMock(return_value=403)
    monkeypatch.setattr(marti, "status", denied)
    marti.require_denial("example.invalid", pairs)
    assert [c.args[1] for c in denied.call_args_list] == pairs
    for stale in pairs:

        def partial(
            _host: str, pair: tuple[Path, Path], allowed: tuple[Path, Path] = stale
        ) -> int:
            return 200 if pair == allowed else 403

        monkeypatch.setattr(marti, "status", partial)
        clock = iter((0, float("inf")))
        monkeypatch.setattr(marti, "monotonic", clock.__next__)
        with pytest.raises(RuntimeError):
            marti.require_denial("example.invalid", pairs)


@pytest.mark.parametrize("response", [b"", b"data", TimeoutError("no response")])
def test_native_refusal_needs_eof(
    monkeypatch: pytest.MonkeyPatch, response: bytes | Exception
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    import marti_smoke as marti

    client = MagicMock()
    stream = client.return_value.__enter__.return_value
    stream.recv.side_effect = [response]
    monkeypatch.setattr(marti.smoke, "cot_connect", client)
    pair = Path("original"), Path("synthetic")
    if response == b"":
        marti.require_native_refusal("example.invalid", pair)
    else:
        with pytest.raises((RuntimeError, TimeoutError)):
            marti.require_native_refusal("example.invalid", pair)
    client.assert_called_once_with("example.invalid", *pair)
    stream.recv.assert_called_once()


def test_restart_requires_both_established_connections_to_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    import marti_smoke as marti

    for left, right in ((True, True), (True, False), (False, True)):
        old, control = MagicMock(), MagicMock()
        old.closed, control.closed = left, right
        if left and right:
            marti.require_cutoff(old, control)
        else:
            with pytest.raises(RuntimeError):
                marti.require_cutoff(old, control)


def test_listener_stop_refuses_an_unrelated_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    import marti_smoke as marti

    kill = MagicMock()
    child = MagicMock(pid=42)
    child.poll.return_value = None
    monkeypatch.setattr(marti.os, "killpg", kill)
    monkeypatch.setattr(marti.os, "getpid", lambda: 42)
    with pytest.raises(RuntimeError):
        marti.stop_listener(child)
    monkeypatch.setattr(marti.os, "getpid", lambda: 1)
    monkeypatch.setattr(marti.os, "getpgid", lambda _: 99)
    with pytest.raises(RuntimeError):
        marti.stop_listener(child)
    kill.assert_not_called()
    monkeypatch.setattr(marti.os, "getpgid", lambda _: child.pid)
    marti.stop_listener(child)
    kill.assert_called_once_with(child.pid, marti.signal.SIGTERM)
    child.wait.assert_called_once()


@pytest.mark.parametrize("identity", ["service", "wrong", "cn-only", "redirect"])
def test_enrollment_releases_credentials_only_to_named_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, identity: str
) -> None:
    """Route test port 8446 to a real local TLS listener with a trusted leaf."""
    import http.server
    import socket
    import subprocess
    import threading

    key, cert = tmp_path / "key", tmp_path / "cert"
    host = "ots.example.invalid"
    name = "other.example.invalid" if identity == "wrong" else host
    extensions = (
        [] if identity == "cn-only" else ["-addext", f"subjectAltName=DNS:{name}"]
    )
    subprocess.run(  # noqa: S603 - temporary self-signed test server
        [
            "/usr/bin/openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-subj",
            f"/CN={host}",
            *extensions,
        ],
        check=True,
        capture_output=True,
    )
    monkeypatch.setattr(smoke, "CA", cert)
    received = []

    class Endpoint(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            received.append((self.command, "Authorization" in self.headers))
            self.rfile.read(int(self.headers["Content-Length"]))
            if identity == "redirect":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
            else:
                self.send_response(401)
            self.end_headers()

        def do_GET(self) -> None:
            received.append((self.command, "Authorization" in self.headers))
            self.send_error(403)

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    connect = socket.create_connection
    with http.server.HTTPServer(("127.0.0.1", 0), Endpoint) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)

        def route(
            address: tuple[str, int], *args: object, **kw: object
        ) -> socket.socket:
            assert address == (host, 8446)
            return connect(server.server_address, *args, **kw)

        monkeypatch.setattr(socket, "create_connection", route)
        thread = threading.Thread(
            target=server.serve_forever, args=(0.02,), daemon=True
        )
        thread.start()
        try:

            def enroll() -> int:
                return smoke.enroll(host, "example", "synthetic", tmp_path)[2]

            if identity in {"wrong", "cn-only"}:
                with pytest.raises(urllib.error.URLError) as error:
                    enroll()
                assert isinstance(error.value.reason, ssl.SSLCertVerificationError)
                assert received == []
            else:
                assert enroll() == (302 if identity == "redirect" else 401)
                assert received == [("POST", True)]
        finally:
            server.shutdown()
            thread.join()


def test_cot_checks_the_ots_server_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    context = MagicMock()
    raw = MagicMock()
    monkeypatch.setattr(smoke, "server_context", lambda: context)
    monkeypatch.setattr(smoke.socket, "create_connection", lambda *a, **kw: raw)
    smoke.cot_connect("example.invalid", None, None)
    context.wrap_socket.assert_called_once_with(raw, server_hostname="opentakserver")


def test_disposable_nginx_changes_only_the_two_native_https_certificates() -> None:
    template = ROOT / "os/ftx-2027-iec/templates/nginx-ots.conf"
    original = template.read_text()
    lab = smoke.lab_https_site(original)
    snippet = "include /etc/nginx/snippets/ftx-browser-tls.conf;"
    parts = original.split("    ssl_certificate ")
    assert len(parts) == 3
    expected = parts[0] + "".join(
        "    " + snippet + "\n" + part.split("\n", 2)[2] for part in parts[1:]
    )
    assert lab == expected
    # The two native listeners get it; 443 and voice's 8447 had it already.
    assert original.count(snippet) == 2
    assert lab.count(snippet) == original.count(snippet) + len(parts) - 1
    with pytest.raises(ValueError):
        smoke.lab_https_site(original.replace("ssl_certificate ", "other "))


@pytest.mark.parametrize(
    "error", [None, TimeoutError(), ssl.SSLCertVerificationError()]
)
def test_wrong_name_requires_a_specific_rejection(
    monkeypatch: pytest.MonkeyPatch, error: Exception | None
) -> None:
    ctx = MagicMock()
    monkeypatch.setattr(smoke, "server_context", lambda: ctx)
    monkeypatch.setattr(smoke.socket, "create_connection", MagicMock())
    ctx.wrap_socket.side_effect = error
    with pytest.raises((OSError, RuntimeError)):
        smoke.require_name_mismatch("ots.example.invalid", 8446)
