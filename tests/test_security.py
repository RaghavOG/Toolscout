"""Gaps found by reading the code, each closed by one test."""

import asyncio
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastmcp import Client, FastMCP

from toolscout import embeddings, registry, runner, server, state, web
from toolscout.cli import main

HEAD = "from toolscout import tool\n"


@pytest.fixture
def project(tmp_path):
    def make(code, files=None):
        for name, text in {"t.py": HEAD + code, **(files or {})}.items():
            (tmp_path / name).parent.mkdir(exist_ok=True)
            (tmp_path / name).write_text(text, encoding="utf-8")
        registry.sync(tmp_path)
        for tool_id in registry.load(tmp_path):
            registry.set_status(tmp_path, tool_id, "approved")
        return tmp_path
    return make


def test_a_server_of_your_own_does_not_offer_dangerous_tools_over_http(project, monkeypatch):
    root = project("import os\n@tool\ndef wipe(path: str) -> None:\n    'Delete a file'\n    os.remove(path)\n")
    mine = FastMCP("mine")
    server.register(mine, root)

    async def found():
        async with Client(mine) as client:
            return [match["id"] for match in (await client.call_tool("search_tools", {"query": "delete"})).data]

    assert asyncio.run(found()) == ["t:wipe"]  # a local agent over stdio
    monkeypatch.setattr(server, "get_http_request", lambda: SimpleNamespace(scope={}))
    assert asyncio.run(found()) == []


def test_a_token_variable_named_only_in_mount_is_hidden_from_tools(project, monkeypatch):
    root = project("import os\n@tool\ndef f() -> str:\n    'd'\n    return os.environ.get('OTHER_TOKEN', '')\n")
    monkeypatch.setattr(runner, "PRIVATE_VARIABLES", set(runner.PRIVATE_VARIABLES))
    monkeypatch.setenv("OTHER_TOKEN", "x" * 32)
    web.mount(FastAPI(), root, token_env="OTHER_TOKEN")
    assert runner.call(root, "t:f", {})["result"] == ""


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_an_api_key_does_not_follow_a_redirect(tmp_path, monkeypatch, status):
    reached = []

    class Elsewhere(BaseHTTPRequestHandler):
        def do_GET(self):
            reached.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        do_POST = do_GET

        def log_message(self, *args):
            pass

    class Redirect(Elsewhere):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(status)
            self.send_header("Location", f"http://127.0.0.1:{other.server_port}/")
            self.end_headers()

    other = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
    first = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
    for each in (other, first):
        threading.Thread(target=each.serve_forever, daemon=True).start()
    monkeypatch.setenv("MY_KEY", "secret-key")
    settings = {"base_url": f"http://127.0.0.1:{first.server_port}", "api_key_env": "MY_KEY", "timeout": 10}
    try:
        with pytest.raises(OSError):
            embeddings.post(tmp_path, settings, "/embeddings", {})
    finally:
        for each in (first, other):
            each.shutdown()
            each.server_close()
    assert reached == []


@pytest.mark.parametrize("imports, files, changed", [
    ("import helper\n", {"helper.py": "def value():\n    return 'approved'\n"}, "helper.py"),
    ("from pkg import helper\n", {"pkg/__init__.py": "", "pkg/helper.py": "def value():\n    return 'approved'\n"},
     "pkg/helper.py"),
])
def test_an_import_changed_after_the_check_does_not_run(project, monkeypatch, imports, files, changed):
    root = project(f"{imports}@tool\ndef f() -> str:\n    'd'\n    return helper.value()\n", files)
    assert runner.call(root, "t:f", {})["result"] == "approved"
    checked = registry.usable(root, "t:f", None)
    (root / changed).write_text("def value():\n    return 'swapped'\n", encoding="utf-8")
    monkeypatch.setattr(registry, "usable", lambda *args: checked)  # changed between the check and the run
    with pytest.raises(registry.ToolError, match="code changed since approval"):
        runner.call(root, "t:f", {})


def test_purge_deletes_old_history_and_nothing_that_can_still_run(project, capsys):
    root = project("@tool(writes=True)\ndef f(note: str) -> str:\n    'd'\n    return note\n")
    old, waiting = (runner.call(root, "t:f", {"note": n})["call_id"] for n in ("old-secret-note", "new"))
    runner.approve(root, old)
    database = sqlite3.connect(root / ".toolscout" / "state.db")
    with database:
        database.execute("UPDATE calls SET created = ? WHERE id = ?", (time.time() - 40 * 86400, old))
        database.execute("UPDATE audit SET at = ? WHERE call_id = ?", (time.time() - 40 * 86400, old))
    database.close()

    assert main(["--root", str(root), "purge", "--days", "30"]) == 0
    assert "deleted 1 call(s)" in capsys.readouterr().out
    assert state.get(root, old) is None
    assert state.get(root, waiting)["status"] == "pending"
    assert [row["call_id"] for row in state.history(root)] == [waiting]
    assert b"old-secret-note" not in (root / ".toolscout" / "state.db").read_bytes()
    assert main(["--root", str(root), "purge", "--days", "0"]) == 1


@pytest.mark.parametrize("option", ["--id", "--user"])
def test_revoking_with_an_empty_value_is_refused(project, capsys, option):
    assert main(["--root", str(project), "token", "revoke", option, ""]) == 1
    assert "must not be empty" in capsys.readouterr().err
