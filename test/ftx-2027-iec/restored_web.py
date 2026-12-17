"""Serve the restored OTS API on an ephemeral local socket in the CI lab."""

import os
import ssl
import sys
from pathlib import Path

from opentakserver.app import create_app
from werkzeug.serving import make_server

if __name__ == "__main__":
    home = Path.cwd()
    if (
        os.geteuid() == 0
        or home != Path(os.environ["OTS_DATA_FOLDER"])
        or home == Path("/var/lib/ots")
    ):
        raise RuntimeError("requires disposable unprivileged standby")

    def safe_failure(kind: type, _error: object, _trace: object) -> None:
        with os.fdopen(int(sys.argv[1]), "w") as signal:
            print(kind.__name__, file=signal)

    sys.excepthook = safe_failure
    app = create_app(cli=False)
    if app.config["SQLALCHEMY_DATABASE_URI"] != os.environ["SQLALCHEMY_DATABASE_URI"]:
        raise RuntimeError("unexpected restored database")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain("ca/ftx-browser/server.pem", "ca/ftx-browser/server.key")
    tls.load_verify_locations("ca/ca.pem")
    tls.verify_mode = ssl.CERT_REQUIRED
    with make_server("ots.ftx.lan", 0, app, ssl_context=tls) as server:
        with os.fdopen(int(sys.argv[1]), "w") as ready:
            print(server.server_port, file=ready)
        server.serve_forever()
