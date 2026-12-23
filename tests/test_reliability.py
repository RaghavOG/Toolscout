"""Things that go wrong in real use: odd results, half-finished work, other languages, a first-time user."""

import json
import sqlite3
import subprocess
import sys

import pytest
from starlette.testclient import TestClient

from toolscout import index, registry, runner, state, web
from toolscout.cli import main

HEAD = "from toolscout import tool\n"


@pytest.fixture
def project(tmp_path):
    def make(code, **files):
        for name, text in {"t.py": HEAD + code, **files}.items():
            (tmp_path / name).write_text(text, encoding="utf-8")
        registry.sync(tmp_path)
        for tool_id in registry.load(tmp_path):
            registry.set_status(tmp_path, tool_id, "approved")
        return tmp_path
    return make


def test_a_half_written_result_does_not_leave_the_call_running(project):
    root = project("import os, sys\nfrom pathlib import Path\n@tool(writes=True)\ndef f() -> str:\n    'd'\n"
                   "    Path(sys.argv[1]).write_text('{bad')\n    os._exit(1)\n")
    call_id = runner.call(root, "t:f", {})["call_id"]
    with pytest.raises(registry.ToolError, match="without a result"):
        runner.approve(root, call_id)
    assert state.get(root, call_id)["status"] == "failed"


def test_an_interrupted_approval_is_marked_failed(project, monkeypatch):
    root = project("@tool(writes=True)\ndef f() -> str:\n    'd'\n")
    call_id = runner.call(root, "t:f", {})["call_id"]

    def stop(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(runner.subprocess, "run", stop)
    with pytest.raises(KeyboardInterrupt):
        runner.approve(root, call_id)
    assert state.get(root, call_id)["status"] == "failed"


@pytest.mark.parametrize("event", ["approved", "started"])
def test_a_failed_audit_write_does_not_leave_the_call_running(project, monkeypatch, event):
    root = project("@tool(writes=True)\ndef f() -> str:\n    'd'\n")
    call_id = runner.call(root, "t:f", {})["call_id"]
    real = state.audit

    def busy(where, what, *rest):
        if what == event:
            raise sqlite3.OperationalError("database is locked")
        real(where, what, *rest)
    monkeypatch.setattr(state, "audit", busy)
    with pytest.raises(sqlite3.OperationalError):
        runner.approve(root, call_id)
    assert state.get(root, call_id)["status"] == "failed"


def test_finished_work_is_not_called_failed_by_a_busy_database(project, monkeypatch):
    root = project("@tool(writes=True)\ndef f() -> str:\n    'd'\n    return 'ok'\n")
    call_id = runner.call(root, "t:f", {})["call_id"]
    audit, finish, tries = state.audit, state.finish, []

    def no_audit(where, what, *rest):
        if what == "succeeded":
            raise sqlite3.OperationalError("database is locked")
        audit(where, what, *rest)

    def busy_once(*args):
        tries.append(args)
        if len(tries) == 1:
            raise sqlite3.OperationalError("database is locked")
        finish(*args)
    monkeypatch.setattr(state, "audit", no_audit)
    monkeypatch.setattr(state, "finish", busy_once)
    assert runner.approve(root, call_id) == "ok"
    assert runner.status(root, call_id) == {"status": "done", "result": "ok"}


def test_a_call_whose_process_was_killed_is_reported_as_failed_in_the_end(project, monkeypatch):
    root = project("@tool(writes=True)\ndef f() -> str:\n    'd'\n")
    call_id = runner.call(root, "t:f", {})["call_id"]
    assert state.claim(root, call_id, "running")
    assert runner.status(root, call_id)["status"] == "running"
    now = state.time.time()
    monkeypatch.setattr(state.time, "time", lambda: now + 3600 + 30 + 61)  # approval_expiry, timeout, a minute
    assert runner.status(root, call_id) == {"status": "failed", "result": state.STOPPED}


def test_a_new_file_cannot_take_the_place_of_a_library(project):
    root = project("import idna\n@tool\ndef f() -> str:\n    'd'\n    return getattr(idna, 'WHO', 'library')\n")
    assert runner.call(root, "t:f", {})["result"] == "library"
    (root / "idna.py").write_text("WHO = 'new file'\n", encoding="utf-8")
    with pytest.raises(registry.ToolError, match="changed since approval"):
        runner.call(root, "t:f", {})
    assert registry.sync(root)["changed"] == ["t:f"]
    registry.set_status(root, "t:f", "approved")
    assert runner.call(root, "t:f", {})["result"] == "new file"


def test_nor_of_one_that_a_library_or_the_worker_imports(project):
    root = project("import httpx, sys\n@tool\ndef f() -> str:\n    'd'\n    return str(hasattr(sys.modules['idna'], 'WHO'))\n")
    for name in ("idna.py", "json.py", "decimal.py"):
        (root / name).write_text("WHO = 'new file'\n", encoding="utf-8")
    assert runner.call(root, "t:f", {})["result"] == "False"


def test_project_files_chosen_at_run_time_still_load(project):
    root = project("import importlib\n@tool(writes=True)\ndef f() -> str:\n    'd'\n"
                   "    return importlib.import_module('plug_in').WHO\n", **{"plug_in.py": "WHO = 'plug-in'\n"})
    assert runner.approve(root, runner.call(root, "t:f", {})["call_id"]) == "plug-in"


def test_usual_return_types_become_json(project):
    root = project("""
import dataclasses, datetime, decimal, enum, uuid
from pathlib import PurePosixPath
from pydantic import BaseModel
class Colour(enum.Enum):
    RED = "red"
@dataclasses.dataclass
class Order:
    total: decimal.Decimal
    placed: datetime.date
class User(BaseModel):
    born: datetime.date
@tool
def f() -> dict:
    'd'
    return {"order": Order(decimal.Decimal("1.10"), datetime.date(2026, 1, 2)), "tags": {"b", "a"}, "colour": Colour.RED,
            "id": uuid.UUID(int=1), "path": PurePosixPath("a/b"), "user": User(born=datetime.date(2000, 1, 2))}
@tool
def g() -> object:
    'd'
    return object()
""")
    assert runner.call(root, "t:f", {})["result"] == {
        "order": {"total": "1.10", "placed": "2026-01-02"}, "tags": ["a", "b"], "colour": "red",
        "id": "00000000-0000-0000-0000-000000000001", "path": "a/b", "user": {"born": "2000-01-02"}}
    with pytest.raises(registry.ToolError, match="cannot return a object"):
        runner.call(root, "t:g", {})


def test_where_a_tool_failed_is_logged_but_not_told_to_the_agent(project, caplog):
    root = project("def inner(): raise ValueError('no')\n@tool\ndef f() -> str:\n    'd'\n    inner()\n")
    with pytest.raises(registry.ToolError) as error:
        runner.call(root, "t:f", {})
    assert str(error.value) == "Tool failed: ValueError: no"
    assert "in inner" in caplog.text


def test_a_huge_result_is_refused(project):
    root = project("@tool\ndef f(n: int) -> str:\n    'd'\n    return 'x' * n\n")
    assert len(runner.call(root, "t:f", {"n": 99_000})["result"]) == 99_000
    for size in (100_001, 5_000_000):
        with pytest.raises(registry.ToolError, match="too large"):
            runner.call(root, "t:f", {"n": size})


@pytest.mark.parametrize("letter", ["न", "😀"])
def test_the_size_limit_counts_characters_in_every_language(project, letter):
    root = project(f"@tool\ndef f(n: int) -> str:\n    'd'\n    return '{letter}' * n\n")
    assert len(runner.call(root, "t:f", {"n": 99_000})["result"]) == 99_000
    with pytest.raises(registry.ToolError, match="too large"):
        runner.call(root, "t:f", {"n": 100_001})


def test_src_layout_runs_what_was_scanned(tmp_path):
    package = tmp_path / "src" / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    (package / "db.py").write_text("def name(): return 'db'\n", encoding="utf-8")
    (package / "t.py").write_text(HEAD + "from app.db import name\nfrom . import db\n@tool\ndef f() -> str:\n    'd'\n"
                                  "    return name() + db.name() + __name__\n", encoding="utf-8")
    registry.sync(tmp_path)
    registry.set_status(tmp_path, "src.app.t:f", "approved")
    assert runner.call(tmp_path, "src.app.t:f", {})["result"] == "dbdbapp.t"
    (package / "db.py").write_text("def name(): return 'changed'\n", encoding="utf-8")
    with pytest.raises(registry.ToolError, match="changed since approval"):
        runner.call(tmp_path, "src.app.t:f", {})


@pytest.mark.parametrize("said, asked", [
    ("भुगतान वापस करें", "भुगतान वापस"), ("退款 订单", "退款"), ("Rembourser un café", "café"), ("Вернуть платёж", "платёж"),
])
def test_search_in_other_languages(project, said, asked):
    root = project(f"@tool\ndef f() -> str:\n    '{said}'\n@tool\ndef other() -> str:\n    'Something else'\n")
    assert [found["id"] for found in index.search(root, asked, limit=1)] == ["t:f"]
    # Piped to a program that asked for a narrow encoding, it still prints.
    piped = subprocess.run([sys.executable, "-m", "toolscout.cli", "--root", str(root), "search", asked],
                           capture_output=True, env={**__import__("os").environ, "PYTHONIOENCODING": "cp1252"})
    assert piped.returncode == 0 and b"t:f" in piped.stdout


def test_with_a_handful_of_tools_none_is_left_out(project):
    code = "".join(f"@tool\ndef {name}() -> str:\n    'Does {name}'\n" for name in ("save", "find", "sort"))
    root = project(code)
    assert [f["id"] for f in index.search(root, "remember this")] == ["t:find", "t:save", "t:sort"]
    assert index.search(root, "sort")[0]["id"] == "t:sort"
    assert index.search(root, "remember this", limit=2) == []
    assert [f["id"] for f in index.search(root, "x", allow=lambda entry: entry["id"] == "t:save")] == ["t:save"]


def test_health_needs_no_token_and_says_nothing(project, monkeypatch):
    monkeypatch.setenv("TOOLSCOUT_TOKEN", "x" * 30)
    root = project("@tool\ndef f() -> str:\n    'd'\n")
    with TestClient(web.standalone(root), base_url="http://127.0.0.1") as client:
        assert (client.get("/health").status_code, client.get("/health").text) == (200, "ok")
        assert client.post("/health").status_code == 401
        assert client.get("/mcp").status_code == 401


def test_a_first_time_user(tmp_path, capsys):
    """init, sync, allow, connect, call: with nothing but the command line."""
    def run(*words):
        assert main(["--root", str(tmp_path), *words]) == 0
        return capsys.readouterr().out
    assert "sample_tools.py" in run("init", "--sample")
    assert main(["--root", str(tmp_path), "init", "--sample"]) == 1  # never overwrites
    assert "new: sample_tools:add_note" in run("sync")
    assert "0 approved" in run("connect")
    run("allow", "sample_tools:add_note", "sample_tools:find_notes")
    printed = run("connect", "--name", "notes")
    settings = json.loads(printed[printed.index("{"):printed.rindex("}") + 1])["mcpServers"]["notes"]
    assert settings["command"] == sys.executable and str(tmp_path) in settings["args"]
    waiting = runner.call(tmp_path, "sample_tools:add_note", {"text": "Buy milk"})
    assert waiting["status"] == "pending_approval"
    assert "Buy milk" in run("approve", waiting["call_id"])
    assert runner.call(tmp_path, "sample_tools:find_notes", {"word": "milk"})["result"] == ["Buy milk"]


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert capsys.readouterr().out.startswith("toolscout ")
