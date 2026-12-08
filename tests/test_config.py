"""Everything toolscout.toml can change."""

import asyncio
import json
import shutil
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from starlette.testclient import TestClient

from toolscout import cli, config, embeddings, index, registry, runner, state, web
from toolscout.registry import ToolError
from toolscout.server import build, register

SAMPLE = Path(__file__).parent.parent / "examples" / "shop" / "orders.py"
GET, LIST, REFUND = "orders:get_order", "orders:list_orders", "orders:refund_order"


@pytest.fixture
def shop(tmp_path):
    shutil.copy(SAMPLE, tmp_path / "orders.py")
    registry.sync(tmp_path)
    for tool_id in (GET, LIST, REFUND):
        registry.set_status(tmp_path, tool_id, "approved")
    return tmp_path


def write(root, text):
    (root / "toolscout.toml").write_text(text, encoding="utf-8")


@pytest.mark.parametrize("text", [
    "[nonsense]\n", "[run]\ntimout = 5\n", "[run]\ntimeout = '5'\n", "[run]\ntimeout = 0\n",
    "[approval]\neffects = ['everything']\n", "[server]\ntransport = 'ftp'\n",
    "[embeddings]\nbase_url = 'file:///etc'\n", "not toml",
])
def test_mistakes_are_refused(tmp_path, text):
    write(tmp_path, text)
    with pytest.raises(ToolError):
        config.load(tmp_path)


def test_template_is_valid_and_matches_defaults(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init"]) == 0
    assert config.load(tmp_path) == config.DEFAULTS
    uncommented = "\n".join(line[2:] for line in config.template().splitlines()[4:] if line.startswith("# "))
    assert tomllib.loads(uncommented) == config.DEFAULTS
    assert cli.main(["--root", str(tmp_path), "init"]) == 1  # never overwrites


def test_config_command_never_prints_a_key(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key-123")
    write(tmp_path, "embeddings = 'openai'\n")
    assert cli.main(["--root", str(tmp_path), "config"]) == 0
    out = capsys.readouterr().out
    assert "OPENAI_API_KEY is set" in out and "not-a-real-key" not in out


@pytest.fixture
def model_server():
    """A stand-in for any OpenAI-compatible server (Ollama, vLLM, a gateway)."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body, self.headers.get("Authorization")))
            if self.path == "/v1/embeddings":
                reply = {"data": [{"index": i, "embedding": [1.0, float("refund" in text.lower())]}
                                  for i, text in enumerate(body["input"])]}
            else:
                reply = {"choices": [{"message": {"content": '{"best": [2]}'}}]}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1", seen
    httpd.shutdown()
    httpd.server_close()


def test_your_own_model_server(shop, model_server, monkeypatch):
    url, seen = model_server
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leave")
    write(shop, f"[embeddings]\nprovider = 'openai'\nbase_url = '{url}'\nmodel = 'my-embedder'\n"
                f"[rerank]\nprovider = 'openai'\nbase_url = '{url}'\nmodel = 'my-chat'\njson_mode = false\n")
    assert len(index.search(shop, "refund")) == 3
    assert {path for path, _, _ in seen} == {"/v1/embeddings", "/v1/chat/completions"}
    assert {body["model"] for _, body, _ in seen} == {"my-embedder", "my-chat"}
    assert "response_format" not in seen[-1][1]
    # The OpenAI key is not sent to another address.
    assert {auth for _, _, auth in seen} == {None}


def test_a_named_key_is_sent_to_your_server(shop, model_server, monkeypatch):
    url, seen = model_server
    monkeypatch.setenv("MY_KEY", "abc")
    write(shop, f"[embeddings]\nprovider = 'openai'\nbase_url = '{url}'\napi_key_env = 'MY_KEY'\n")
    index.search(shop, "refund")
    assert seen[0][2] == "Bearer abc"


PLUGINS = '''
from pathlib import Path

from toolscout.state import SqliteStore


def embed(texts):
    return [[1.0, float("refund" in text.lower())] for text in texts]


def rerank(query, candidates):
    return [tool_id for tool_id, _ in reversed(candidates)]


def search(query, tools, limit):
    return ["orders:not_a_tool", "orders:list_orders"]


def broken(*args):
    raise RuntimeError("down")


class Store(SqliteStore):
    def __init__(self, root):
        self.path = Path(root) / "my_own.db"
'''


def test_your_own_search_models_and_database(shop):
    (shop / "my_plugins.py").write_text(PLUGINS)
    write(shop, "search = 'my_plugins:search'\n")
    assert [m["id"] for m in index.search(shop, "x")] == [LIST]  # unknown ids are dropped
    write(shop, "search = 'my_plugins:broken'\n")
    assert index.search(shop, "refund")[0]["id"] == REFUND  # falls back to built-in
    write(shop, "embeddings = 'my_plugins:embed'\nrerank = 'my_plugins:rerank'\n")
    assert len(index.search(shop, "refund")) == 3
    write(shop, "embeddings = 'my_plugins:broken'\n")
    assert index.search(shop, "refund")[0]["id"] == REFUND
    write(shop, "[storage]\nstate = 'my_plugins:Store'\n")
    call_id = runner.call(shop, REFUND, {"order_id": "1001"})["call_id"]
    assert (shop / "my_own.db").exists() and [c["id"] for c in state.pending(shop)] == [call_id]
    assert runner.approve(shop, call_id)["refunded"] == "1001"
    write(shop, "search = 'no_such_module:thing'\n")
    with pytest.raises(ToolError, match="cannot load"):
        index.search(shop, "x")


def test_storage_folder_and_search_limit(shop, monkeypatch):
    write(shop, "[storage]\ndirectory = 'var/scout'\n[search]\nlimit = 1\nmax_limit = 2\n")
    monkeypatch.setattr(embeddings, "configured", lambda root: ("fake", lambda texts: [[1.0, 0.0] for _ in texts]))
    assert len(index.search(shop, "order")) == 1
    assert len(index.search(shop, "order", 10)) == 2
    assert (shop / "var" / "scout" / "index.db").exists()


def test_changing_the_approval_policy_sends_tools_back_to_review(tmp_path):
    (tmp_path / "m.py").write_text(
        "from pathlib import Path\nfrom toolscout import tool\n\n"
        "@tool\ndef save(name: str):\n    Path(name).write_text('x')\n\n"
        "@tool(writes=True)\ndef labelled():\n    pass\n")
    registry.sync(tmp_path)
    for tool_id in ("m:save", "m:labelled"):
        registry.set_status(tmp_path, tool_id, "approved")
    write(tmp_path, "[approval]\ntrusted = ['m:save', 'm:labelled']\n")
    registry.sync(tmp_path)
    tools = registry.load(tmp_path)
    assert tools["m:save"]["writes"] is False and tools["m:save"]["status"] == "pending"
    assert tools["m:labelled"]["writes"] is True  # a label cannot be switched off from here


def test_excluded_folders_are_not_offered(tmp_path):
    (tmp_path / "legacy").mkdir()
    shutil.copy(SAMPLE, tmp_path / "legacy" / "orders.py")
    write(tmp_path, "[scan]\nexclude = ['legacy']\n")
    registry.sync(tmp_path)
    assert registry.load(tmp_path) == {}


def test_tool_environment_and_interpreter(tmp_path, monkeypatch):
    (tmp_path / "m.py").write_text(
        "import os\nfrom toolscout import tool\n\n@tool\ndef env():\n"
        "    return [os.environ.get(n) for n in ('DATABASE_URL', 'SECRET', 'TOOLSCOUT_TOKEN', 'MY_TOKEN')]\n")
    registry.sync(tmp_path)
    registry.set_status(tmp_path, "m:env", "approved")
    (tmp_path / "tools.env").write_text("# comment\nDATABASE_URL=sqlite:///shop.db\nSECRET=s\n")
    for name in ("DATABASE_URL", "SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TOOLSCOUT_TOKEN", "t")
    monkeypatch.setenv("MY_TOKEN", "m")
    write(tmp_path, "[run]\nenv_file = 'tools.env'\nhide_env = ['SECRET']\n[server]\ntoken_env = 'MY_TOKEN'\n")
    assert runner.call(tmp_path, "m:env", {})["result"] == ["sqlite:///shop.db", None, None, None]
    write(tmp_path, "[run]\npython = 'nowhere/python.exe'\n")
    with pytest.raises(ToolError, match="run.python"):
        runner.call(tmp_path, "m:env", {})


def test_server_name_and_your_own_mcp_server(shop):
    write(shop, "[server]\nname = 'acme'\n")
    assert build(shop).name == "acme"
    mine = FastMCP("mine")

    @mine.tool
    def hello() -> str:
        return "hi"

    register(mine, shop, prefix="shop_")

    async def run():
        async with Client(mine) as client:
            names = {t.name for t in await client.list_tools()}
            found = await client.call_tool("shop_search_tools", {"query": "refund"})
            return names, found.data

    names, found = asyncio.run(run())
    assert names == {"hello", "shop_search_tools", "shop_load_tool", "shop_call_tool", "shop_get_call"}
    assert found[0]["id"] == REFUND


def test_standalone_http_server_is_guarded(shop, monkeypatch):
    write(shop, "[server]\npath = '/agent'\ntoken_env = 'MY_TOKEN'\n")
    monkeypatch.delenv("MY_TOKEN", raising=False)
    assert cli.main(["--root", str(shop), "mcp", "--transport", "http"]) == 1
    token = "x" * 32
    monkeypatch.setenv("MY_TOKEN", token)
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    with TestClient(web.standalone(shop), base_url="http://127.0.0.1") as client:
        headers = {"Accept": "application/json, text/event-stream"}
        assert client.post("/agent", json=hello, headers=headers).status_code == 401
        assert client.post("/agent", json=hello, headers={**headers, "Authorization": f"Bearer {token}"}).status_code == 200
