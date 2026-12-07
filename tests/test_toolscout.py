import asyncio
import shutil
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from toolscout import embeddings, index, registry, runner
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
    assert runner.call(project, GET, {"order_id": "1001"})["total"] == 450.0


def test_write_tools_never_run_yet(project):
    allow(project, REFUND)
    with pytest.raises(ToolError, match="changes data"):
        runner.call(project, REFUND, {"order_id": "1001"})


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
    assert runner.call(tmp_path, "noisy:shout", {"word": "hi"}) == "HI"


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
    assert names == ["call_tool", "load_tool", "search_tools"]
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
    assert runner.call(project, GET, {"order_id": "1001"})["total"] == 450.0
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
    assert runner.call(tmp_path, "main:read", {}) == 1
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
    index.search(project, "give money back")
    assert seen == ["give money back"]


def test_search_survives_missing_key(project, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.chdir(project)
    (project / "toolscout.toml").write_text('embeddings = "openai"\n')
    allow(project, GET)
    assert index.search(project, "order")[0]["id"] == GET
