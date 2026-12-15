"""Dependency-free mock HTTP endpoint for the HTTP Pull driver host.

Serves a fixed JSON measurement document over loopback so the packaged
``drivers/http-pull`` flow can be exercised without external systems. Only the
Python standard library is used; nothing leaves the machine.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18080
DEVICE_ID = "DEV-001"
TEMPERATURE = 23.5
HUMIDITY = 45


def _payload() -> bytes:
    document = {
        "deviceId": DEVICE_ID,
        "timestamp": datetime.now(UTC).isoformat(),
        "temperature": TEMPERATURE,
        "humidity": HUMIDITY,
    }
    return json.dumps(document).encode("utf-8")


class MockMeasurementHandler(BaseHTTPRequestHandler):
    """Return the measurement document for GET and 405 for every other method."""

    server_version = "InduHubMock/1.0"

    def do_GET(self) -> None:
        body = _payload()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _method_not_allowed(self) -> None:
        body = b'{"error": "method not allowed"}'
        self.send_response(405)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Allow", "GET")
        self.end_headers()
        self.wfile.write(body)

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_OPTIONS = _method_not_allowed

    def log_message(self, fmt: str, *args: object) -> None:
        # One stdout line per request; the default logger is two lines and goes
        # to stderr, which makes the local smoke output noisy.
        print(f"{self.client_address[0]} {self.command} {self.path} -> {fmt % args}")


def build_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> HTTPServer:
    """Create the mock server without starting it.

    Passing ``port=0`` binds an ephemeral port, which keeps tests from competing
    for the default ``18080``.
    """
    server = HTTPServer((host, port), MockMeasurementHandler)
    server.timeout = 5
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Serve a local mock JSON measurement endpoint for the HTTP Pull driver."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18080)
    args = parser.parse_args(argv)

    server = build_server(args.host, args.port)
    bound_host, bound_port = server.server_address[:2]
    print(f"mock HTTP endpoint listening on http://{bound_host}:{bound_port}/measurements")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
