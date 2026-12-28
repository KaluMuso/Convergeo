"""Idle keep-alive race behind the rare Caddy 502 ("EOF" on a reused upstream connection).

Caddy reuses idle upstream connections for 2 minutes. uvicorn closes idle ones after 5 seconds
by default, so a request sent just after that is written to a closed socket. The image sets
UVICORN_TIMEOUT_KEEP_ALIVE past Caddy's idle time; these tests run a real uvicorn to show the
race with the default and its absence with the image setting (idle gap kept short by comparing
against uvicorn's own 5 second default).
"""

from __future__ import annotations

import http.client
import os
import re
import socket
import subprocess
import sys
import textwrap
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

DOCKERFILE = Path(__file__).resolve().parents[3] / "infra" / "api.Dockerfile"
CADDY_UPSTREAM_IDLE_SECONDS = 120  # Caddy reverse_proxy transport default (2 minutes)
IDLE_GAP_SECONDS = 6.5  # longer than uvicorn's 5 s default


def _image_keepalive() -> int:
    match = re.search(r"^ENV UVICORN_TIMEOUT_KEEP_ALIVE=(\d+)\s*$", DOCKERFILE.read_text(), re.M)
    assert match, "api.Dockerfile must set UVICORN_TIMEOUT_KEEP_ALIVE"
    return int(match.group(1))


def test_image_keeps_idle_connections_longer_than_caddy() -> None:
    assert _image_keepalive() > CADDY_UPSTREAM_IDLE_SECONDS


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _uvicorn(tmp_path: Path, keepalive: str | None) -> Iterator[int]:
    (tmp_path / "ka_app.py").write_text(
        textwrap.dedent(
            """
            async def app(scope, receive, send):
                if scope["type"] != "http":
                    return
                await send({"type": "http.response.start", "status": 200,
                            "headers": [(b"content-length", b"2")]})
                await send({"type": "http.response.body", "body": b"ok"})
            """
        )
    )
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("UVICORN_")}
    if keepalive is not None:
        env["UVICORN_TIMEOUT_KEEP_ALIVE"] = keepalive
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "uvicorn", "ka_app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise AssertionError("uvicorn did not start")
        yield port
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def _second_request_after_idle(port: int) -> str:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", "/")
    assert conn.getresponse().read() == b"ok"
    time.sleep(IDLE_GAP_SECONDS)
    try:
        conn.request("GET", "/")  # the same reused connection, as Caddy does
        return conn.getresponse().read().decode()
    except (http.client.RemoteDisconnected, ConnectionError, BrokenPipeError):
        return "dropped"
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("keepalive", "expected"),
    [(None, "dropped"), (str(_image_keepalive()), "ok")],
    ids=["uvicorn-default-5s-races", "image-setting-does-not"],
)
def test_reused_connection_after_idle_gap(
    tmp_path: Path, keepalive: str | None, expected: str
) -> None:
    with _uvicorn(tmp_path, keepalive) as port:
        assert _second_request_after_idle(port) == expected
