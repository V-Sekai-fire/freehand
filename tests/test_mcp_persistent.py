"""One persistent MCP server, however many callers ask for it at once."""
from __future__ import annotations

import errno
import json
import socket
import sys
import threading
import time

import pytest

from freehand import cli, mcp, session

pytestmark = pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="Unix sockets required")

# Writes a line to its log when it starts, so the log says how many were started.
SERVER = """
import json, os, sys, time
with open(sys.argv[1], "a") as log:
    log.write(f"{os.getpid()}\\n")
time.sleep(float(sys.argv[2]))
for line in sys.stdin:
    m = json.loads(line)
    if m.get("method") == "initialize":
        res = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {}}
    elif m.get("method") == "tools/call":
        time.sleep(float(m["params"]["arguments"].get("seconds", 0)))
        res = {"content": [{"type": "text", "text": "pong"}]}
    else:
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}), flush=True)
"""


@pytest.fixture
def add(tmp_path):
    """Set up a persistent server whose start takes some seconds; returns its spec and its log of starts."""
    socks = []

    def make(start_s=0.0):
        script, log = tmp_path / "server.py", tmp_path / "starts.log"
        script.write_text(SERVER)
        assert cli.main(["mcp", "add", "one", "--persistent", "--", sys.executable, str(script), str(log),
                         str(start_s)]) == 0
        spec = session.load_settings()["mcp_servers"]["one"]
        socks.append(mcp._socket_path("one", spec))
        return spec, log

    yield make
    for sock in socks:
        try:
            mcp._sock_call(sock, {"op": "stop"}, timeout=5.0)
        except (OSError, mcp.McpError, ValueError):
            pass


def starts(log):
    return len(log.read_text().splitlines())


def together(spec, seconds):
    """Call the tool once for each of *seconds*, all at the same moment; what each caller got."""
    got = [None] * len(seconds)
    gate = threading.Barrier(len(seconds))

    def one(i):
        gate.wait()
        try:
            with mcp.open_client("one", spec, timeout=30) as client:
                got[i] = mcp.result_text(client.call("ping", {"seconds": seconds[i]}))
        except Exception as exc:  # noqa: BLE001 - the assertion shows it
            got[i] = repr(exc)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(len(seconds))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return got


def test_callers_that_arrive_together_start_one_server(add):
    spec, log = add(start_s=0.5)
    assert together(spec, [0] * 6) == ["pong"] * 6
    assert starts(log) == 1


def test_a_server_busy_with_a_slow_call_is_not_replaced(add):
    spec, log = add()
    assert together(spec, [0]) == ["pong"]
    slow = []
    first = threading.Thread(target=lambda: slow.extend(together(spec, [3.0])))
    first.start()
    time.sleep(0.5)                         # the slow call is under way, for longer than a ping is waited for
    assert together(spec, [0, 0]) == ["pong"] * 2
    first.join()
    assert slow == ["pong"] and starts(log) == 1


def test_a_server_that_leaves_does_not_take_its_successors_socket(add):
    spec, _log = add()
    sock = mcp._socket_path("one", spec)
    old = threading.Thread(target=mcp.serve_daemon, args=("one", spec, 1.5))
    old.start()
    deadline = time.time() + 10
    while not sock.exists() and time.time() < deadline:
        time.sleep(0.02)
    sock.unlink(missing_ok=True)            # as a caller that took it for dead did
    successor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    with successor:
        successor.bind(str(sock))
        successor.listen(1)
        old.join(timeout=20)
        assert not old.is_alive() and sock.exists()
    sock.unlink()


def test_a_call_that_takes_too_long_is_an_error_in_words(add, capsys):
    add()
    assert cli.main(["mcp", "call", "one", "ping"]) == 0
    capsys.readouterr()
    assert cli.main(["mcp", "call", "one", "ping", json.dumps({"seconds": 1.5}), "--timeout", "0.3"]) == 1
    assert "did not answer within 0.3" in capsys.readouterr().err


def test_a_server_that_cannot_start_fails_at_once(add):
    spec, _log = add()
    spec = {**spec, "command": "/nonexistent/server"}
    session.save_setting("mcp_servers", {"one": spec})
    began = time.time()
    with pytest.raises(mcp.McpError):
        with mcp.open_client("one", spec, timeout=30) as client:
            client.call("ping", {})
    assert time.time() - began < 10         # not the 15 s given to one that is still starting


def test_an_answer_from_a_server_that_has_already_closed_is_read(tmp_path, monkeypatch):
    path = tmp_path / "s"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)

    def answer():
        conn, _ = server.accept()
        with conn:
            assert conn.recv(65536).endswith(b"\n")
            conn.sendall(b'{"ok": true}\n')

    def closed_already(self, how):              # what macOS says once the other side is gone
        raise OSError(errno.ENOTCONN, "Socket is not connected")
    monkeypatch.setattr(socket.socket, "shutdown", closed_already)
    t = threading.Thread(target=answer)
    t.start()
    assert mcp._sock_call(path, {"op": "ping"}, 5.0) == {"ok": True}
    t.join(5)
    server.close()
