import asyncio
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from toolscout import embeddings, index, registry, runner, state
from toolscout.registry import ToolError

SAMPLE = Path(__file__).parent.parent / "examples" / "shop" / "orders.py"
GET = "orders:get_order"
REFUND = "orders:refund_order"


@pytest.fixture
def project(tmp_path):
    shutil.copy(SAMPLE, tmp_path / "orders.py")
    registry.sync(tmp_path)
    return tmp_path


def allow(root, *ids):
    for tool_id in ids:
        registry.set_status(root, tool_id, "approved")


def test_new_tools_are_not_usable_until_approved(project):
    assert {t["status"] for t in registry.load(project).values()} == {"pending"}
    assert index.search(project, "order") == []
    with pytest.raises(ToolError, match="not available"):
        runner.call(project, GET, {"order_id": "1001"})


def test_approved_tool_runs(project):
    allow(project, GET)
    assert runner.call(project, GET, {"order_id": "1001"})["result"]["total"] == 450.0


def test_write_waits_for_approval_and_runs_once(project):
    allow(project, REFUND)
    waiting = runner.call(project, REFUND, {"order_id": "1001"})
    call_id = waiting["call_id"]
    assert waiting["status"] == "pending_approval"
    assert runner.status(project, call_id) == {"status": "pending", "result": None}
    assert [c["id"] for c in state.pending(project)] == [call_id]
    assert runner.approve(project, call_id)["refunded"] == "1001"
    assert runner.status(project, call_id)["status"] == "done"
    with pytest.raises(ToolError, match="No pending call"):
        runner.approve(project, call_id)
    events = [row["event"] for row in state.history(project)]
    assert events == ["succeeded", "started", "approved", "requested"]


def test_denied_expired_or_changed_writes_never_run(project, monkeypatch):
    allow(project, REFUND)
    denied = runner.call(project, REFUND, {"order_id": "1001"})["call_id"]
    runner.deny(project, denied)
    with pytest.raises(ToolError):
        runner.approve(project, denied)

    expired = runner.call(project, REFUND, {"order_id": "1001"})["call_id"]
    later = time.time() + 3601
    with monkeypatch.context() as patched:
        patched.setattr(state.time, "time", lambda: later)
        with pytest.raises(ToolError):
            runner.approve(project, expired)

    stale = runner.call(project, REFUND, {"order_id": "1001"})["call_id"]
    edit(project / "orders.py", '"amount": amount', '"amount": 999')
    registry.sync(project)
    allow(project, REFUND)
    with pytest.raises(ToolError, match="changed after"):
        runner.approve(project, stale)


def test_web_mount_needs_token_and_checks_requests(project, monkeypatch):
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    import toolscout

    monkeypatch.delenv("TOOLSCOUT_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="TOOLSCOUT_TOKEN"):
        toolscout.mount(FastAPI(), project)

    token = "test-token-" + "x" * 24
    monkeypatch.setenv("TOOLSCOUT_TOKEN", token)
    app = FastAPI()
    toolscout.mount(app, project)
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    with TestClient(app) as client:
        assert client.post("/mcp/", json=body).status_code == 401
        assert client.post("/mcp/", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
        evil = {"Authorization": f"Bearer {token}", "Origin": "https://evil.example"}
        assert client.post("/mcp/", json=body, headers=evil).status_code == 403


def test_web_mount_serves_a_real_mcp_client(project, monkeypatch):
    import socket
    import threading
    import time

    import uvicorn
    from fastapi import FastAPI

    import toolscout

    token = "test-token-" + "y" * 24
    monkeypatch.setenv("TOOLSCOUT_TOKEN", token)
    allow(project, GET)
    app = FastAPI()
    toolscout.mount(app, project)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)

        async def talk():
            async with Client(f"http://127.0.0.1:{port}/mcp/", auth=token) as client:
                return await client.call_tool("call_tool", {"tool_id": GET, "arguments": {"order_id": "1001"}})

        assert asyncio.run(talk()).data["result"]["status"] == "paid"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.mark.parametrize("arguments", [{}, {"order_id": 5}, {"order_id": "1", "extra": 1}])
def test_bad_arguments_are_rejected(project, arguments):
    allow(project, GET)
    with pytest.raises(ToolError):
        runner.call(project, GET, arguments)


def test_changed_code_needs_approval_again(project):
    allow(project, GET)
    path = project / "orders.py"
    path.write_text(path.read_text().replace("order not found", "missing"))
    with pytest.raises(ToolError, match="changed"):
        runner.call(project, GET, {"order_id": "1001"})
    assert GET in registry.sync(project)["changed"]
    assert registry.load(project)[GET]["status"] == "pending"


def test_deleted_tools_are_removed(project):
    allow(project, GET)
    (project / "orders.py").unlink()
    assert GET in registry.sync(project)["removed"]
    assert registry.load(project) == {}


def test_scanning_does_not_run_code(tmp_path):
    (tmp_path / "danger.py").write_text(
        "from toolscout import tool\n"
        "open('ran.txt', 'w').close()\n"
        "@tool\ndef hello(name: str):\n    return name\n"
    )
    assert "danger:hello" in registry.sync(tmp_path)["new"]
    assert not (tmp_path / "ran.txt").exists()


def test_printing_does_not_break_the_result(tmp_path):
    (tmp_path / "noisy.py").write_text(
        "from toolscout import tool\n"
        "@tool\nasync def shout(word: str):\n    print('noise')\n    return word.upper()\n"
    )
    registry.sync(tmp_path)
    allow(tmp_path, "noisy:shout")
    assert runner.call(tmp_path, "noisy:shout", {"word": "hi"})["result"] == "HI"


def test_real_mcp_round_trip(project):
    allow(project, GET)

    async def talk():
        transport = StdioTransport(
            command=sys.executable, args=["-m", "toolscout.cli", "--root", str(project), "mcp"]
        )
        async with Client(transport) as client:
            names = sorted(t.name for t in await client.list_tools())
            found = await client.call_tool("search_tools", {"query": "look up orders"})
            loaded = await client.call_tool("load_tool", {"tool_id": GET})
            called = await client.call_tool("call_tool", {"tool_id": GET, "arguments": {"order_id": "1002"}})
        return names, found, loaded, called

    names, found, loaded, called = asyncio.run(talk())
    assert names == ["call_tool", "get_call", "load_tool", "search_tools"]
    assert GET in str(found.data)
    assert loaded.data["parameters"]["required"] == ["order_id"]
    assert called.data["result"]["status"] == "shipped"


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_comments_and_descriptions_keep_approval(project):
    allow(project, GET)
    edit(project / "orders.py", "Look up one order by its id.", "Fetch a single order.")
    edit(project / "orders.py", "ORDERS = {", "# a comment\nORDERS = {")
    assert runner.call(project, GET, {"order_id": "1001"})["result"]["total"] == 450.0
    report = registry.sync(project)
    assert report["described"] == [GET]
    assert report["changed"] == []
    assert registry.load(project)[GET]["status"] == "approved"


def test_change_in_an_imported_file_needs_approval(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "helper.py").write_text("def value():\n    return 1\n")
    (tmp_path / "main.py").write_text(
        "from toolscout import tool\nfrom pkg import helper\n"
        "@tool\ndef read():\n    return helper.value()\n"
    )
    registry.sync(tmp_path)
    allow(tmp_path, "main:read")
    assert runner.call(tmp_path, "main:read", {})["result"] == 1
    (tmp_path / "pkg" / "helper.py").write_text("def value():\n    return 2\n")
    with pytest.raises(ToolError, match="changed"):
        runner.call(tmp_path, "main:read", {})
    assert registry.sync(tmp_path)["changed"] == ["main:read"]


def test_broken_file_disables_but_does_not_delete(project):
    allow(project, GET)
    (project / "orders.py").write_text("def broken(:\n")
    report = registry.sync(project)
    assert report["removed"] == []
    assert GET in report["disabled"]
    assert registry.load(project)[GET]["status"] == "pending"


def test_check_mode_writes_nothing(project):
    assert registry.sync(project, check=True)["stale"] is False
    before = (project / registry.MANIFEST).read_text()
    (project / "orders.py").unlink()
    assert registry.sync(project, check=True)["stale"] is True
    assert (project / registry.MANIFEST).read_text() == before


def test_keyword_search_ranks_and_forgets(project):
    allow(project, GET, REFUND)
    assert index.search(project, "refunding a payment")[0]["id"] == REFUND
    registry.set_status(project, REFUND, "blocked")
    assert REFUND not in [m["id"] for m in index.search(project, "refund")]


def test_vectors_find_meaning_and_embed_only_changes(project, monkeypatch):
    seen = []

    def fake(texts):
        seen.extend(texts)
        return [[1.0, 0.0] if ("refund" in t or "money" in t) else [0.0, 1.0] for t in texts]

    monkeypatch.setattr(embeddings, "configured", lambda root: ("fake", fake))
    allow(project, GET, REFUND)
    assert index.search(project, "give money back")[0]["id"] == REFUND
    seen.clear()
    index.search(project, "return a payment")
    assert seen == ["return a payment"]  # only the request, no tool is embedded again


def test_search_survives_missing_key(project, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.chdir(project)
    (project / "toolscout.toml").write_text('embeddings = "openai"\n')
    allow(project, GET)
    assert index.search(project, "order")[0]["id"] == GET


def test_rerank_can_reorder_but_not_add_tools(project, monkeypatch):
    allow(project, GET, REFUND)
    from toolscout import rerank

    def fake(query, candidates):
        return ["orders:does_not_exist", candidates[-1][0], candidates[-1][0]]

    before = [m["id"] for m in index.search(project, "order")]
    monkeypatch.setattr(rerank, "configured", lambda root: fake)
    after = [m["id"] for m in index.search(project, "order")]
    assert sorted(after) == sorted(before)
    assert after[0] == before[-1]


def test_rerank_failure_keeps_the_original_order(project, monkeypatch):
    allow(project, GET, REFUND)
    from toolscout import rerank

    before = index.search(project, "order")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.chdir(project)
    (project / "toolscout.toml").write_text('rerank = "openai"\n')
    assert index.search(project, "order") == before
    assert rerank.configured(project) is not None


EFFECTS = {
    "db_read": ('db.execute("SELECT * FROM t")', "database-read"),
    "db_write": ('db.execute("DELETE FROM t")', "database-write"),
    "db_unknown_sql": ("db.execute(query)", "database-write"),
    "file_write": ('open("x", "w")', "file-write"),
    "path_write": ('pathlib.Path("x").write_text("y")', "file-write"),
    "delete": ('shutil.rmtree("x")', "delete"),
    "process": ('sp.run(["ls"])', "process"),
    "net_read": ('requests.get("u")', "network-read"),
    "net_write": ('requests.post("u")', "network-write"),
    "state": ('CACHE["a"] = 1', "state-write"),
    "state_method": ("CACHE.pop('a')", "state-write"),
    "dynamic": ("eval(query)", "dynamic"),
}


@pytest.mark.parametrize("name", EFFECTS)
def test_known_effects_are_detected(tmp_path, name):
    from toolscout.effects import Project

    line, expected = EFFECTS[name]
    (tmp_path / "m.py").write_text(
        "import pathlib, shutil, requests\nimport subprocess as sp\nCACHE = {}\n"
        f"def f(db, query):\n    {line}\n"
    )
    assert Project(tmp_path).kinds("m.py", "f") == [expected]


def test_reading_has_no_false_alarm(tmp_path):
    from toolscout.effects import Project

    (tmp_path / "m.py").write_text(
        "CACHE = {}\ndef f(items: list):\n    open('x')\n    open('x', 'rb')\n"
        "    local = {}\n    local['a'] = CACHE.get('a')\n    items.append(1)\n    return sorted(items)\n"
    )
    assert Project(tmp_path).kinds("m.py", "f") == []


def test_unlabelled_write_found_through_another_file_waits_for_approval(tmp_path):
    from toolscout import effects

    (tmp_path / "store.py").write_text("import os\ndef wipe(path):\n    os.remove(path)\n")
    (tmp_path / "api.py").write_text(
        "from toolscout import tool\nfrom store import wipe\n\n"
        "@tool\ndef tidy(path: str):\n    \"\"\"Tidy up.\"\"\"\n    wipe(path)\n\n"
        "def helper(x):\n    return tidy(x)\n"
    )
    registry.sync(tmp_path)
    entry = registry.load(tmp_path)["api:tidy"]
    assert entry["writes"] is True
    assert entry["effects"] == ["delete"]
    allow(tmp_path, "api:tidy")
    assert runner.call(tmp_path, "api:tidy", {"path": "nothing"})["status"] == "pending_approval"

    found = {c["id"]: c for c in effects.candidates(tmp_path)}
    assert found["api:helper"] == {"id": "api:helper", "typed": False, "documented": False, "effects": ["delete"]}
    assert "api:tidy" not in found
    tree = "\n".join(effects.render(effects.Project(tmp_path).tree("api.py", "helper")))
    assert "store.py:wipe" in tree and "delete: os.remove" in tree


def test_recursion_does_not_loop(tmp_path):
    from toolscout.effects import Project

    (tmp_path / "m.py").write_text("def a():\n    b()\ndef b():\n    a()\n    open('x', 'a')\n")
    assert Project(tmp_path).kinds("m.py", "a") == ["file-write"]


def test_writes_inside_class_methods_are_found(tmp_path):
    from toolscout.effects import Project

    (tmp_path / "service.py").write_text(
        "class Store:\n    def purge(self, path):\n        path.unlink()\n"
        "class Service:\n    def __init__(self, store):\n        self.store = store\n"
        "    def remove_document(self, path):\n        self.store.purge(path)\n"
    )
    (tmp_path / "api.py").write_text(
        "def run(services, path):\n    services.ingestion.remove_document(path)\n"
        "def vectors(client):\n    client.delete(ids=[1])\n"
        "def look(data: dict):\n    return data.get('a')\n"
    )
    project = Project(tmp_path)
    assert project.kinds("api.py", "run") == ["delete"]
    assert project.kinds("api.py", "vectors") == ["database-write"]
    assert project.kinds("api.py", "look") == []


@pytest.fixture
def review_site(project):
    import threading

    from toolscout import review

    httpd, token = review.server(project)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield project, f"http://127.0.0.1:{httpd.server_address[1]}/", token
    httpd.shutdown()
    httpd.server_close()


def fetch(url, data=None, headers=None):
    import urllib.error
    import urllib.parse
    import urllib.request

    body = urllib.parse.urlencode(data).encode() if data else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers or {}), timeout=10) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def test_review_needs_the_secret_and_the_right_host(review_site):
    root, url, token = review_site
    assert fetch(url)[0] == 403
    assert fetch(url + "?token=wrong")[0] == 403
    assert fetch(url + f"?token={token}", headers={"Host": "evil.example"})[0] == 403
    assert fetch(url, {"token": "wrong", "id": GET, "action": "approved", "seen": "x"})[0] == 403
    assert registry.load(root)[GET]["status"] == "pending"
    status, body = fetch(url + f"?token={token}")
    assert status == 200 and GET in body and "state-write" not in body


def test_review_approves_only_what_was_shown(review_site):
    from toolscout import review

    root, url, token = review_site
    seen = review.fingerprint(registry.load(root)[GET])
    edit(root / "orders.py", "order not found", "something else")
    status, body = fetch(url, {"token": token, "id": GET, "action": "approved", "seen": seen})
    assert status == 200 and "changed since the page was loaded" in body
    assert registry.load(root)[GET]["status"] == "pending"
    seen = review.fingerprint(registry.load(root)[GET])
    fetch(url, {"token": token, "id": GET, "action": "approved", "seen": seen})
    assert registry.load(root)[GET]["status"] == "approved"
    fetch(url, {"token": token, "id": GET, "action": "blocked", "seen": "stale"})
    assert registry.load(root)[GET]["status"] == "blocked"


def test_review_escapes_text_from_the_code(tmp_path):
    from toolscout import review

    (tmp_path / "m.py").write_text(
        "from toolscout import tool\n@tool\ndef f():\n    \"\"\"<script>alert(1)</script>\"\"\"\n"
    )
    body = review.page(tmp_path, "t")
    assert "<script>" not in body and "&lt;script&gt;" in body


def test_a_variable_named_like_a_file_is_not_that_module(tmp_path):
    from toolscout.effects import Project

    (tmp_path / "cache.py").write_text("def pop(key):\n    open(key, 'w')\n")
    (tmp_path / "m.py").write_text("cache = {}\ndef f():\n    return cache.get('a')\n")
    assert Project(tmp_path).tree("m.py", "f")["calls"] == []
    (tmp_path / "n.py").write_text("import cache\ndef f():\n    cache.pop('a')\n")
    assert Project(tmp_path).kinds("n.py", "f") == ["file-write"]


def test_library_objects_do_not_match_project_methods(tmp_path):
    from toolscout.effects import Project

    (tmp_path / "repo.py").write_text("class Repo:\n    def close(self):\n        self.db.commit()\n")
    (tmp_path / "m.py").write_text(
        "import sqlite3\nfrom repo import Repo\n"
        "def reads():\n    db = sqlite3.connect('x')\n    db.close()\n"
        "def writes():\n    r = Repo()\n    r.close()\n"
        "def mixed(flag):\n    db = sqlite3.connect('x')\n    if flag:\n        db = Repo()\n    db.close()\n"
    )
    project = Project(tmp_path)
    assert project.kinds("m.py", "reads") == []
    assert project.kinds("m.py", "writes") == ["database-write"]
    assert project.kinds("m.py", "mixed") == ["database-write"]
