import asyncio
import shutil
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from toolscout import registry, runner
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
    assert registry.search(project, "order") == []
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
    path.write_text(path.read_text() + "\n# edited\n")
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
