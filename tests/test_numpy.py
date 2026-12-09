"""numpy is optional: search gives the same answers with it and without it."""

import builtins
import os
import random

import pytest

from toolscout import cli, embeddings, index

numpy = pytest.importorskip("numpy")


def rows(vectors: dict) -> list[tuple[str, bytes]]:
    return [(tool_id, index._pack(vector)) for tool_id, vector in vectors.items()]


def as_lists(stored: list) -> list:
    return [(tool_id, index._unpack(blob).tolist()) for tool_id, blob in stored]


def random_vector(source: random.Random, length: int = 1536) -> list[float]:
    return [source.gauss(0, 1) for _ in range(length)]


def test_both_ways_rank_the_same():
    source = random.Random(1)
    stored = rows({f"tool{i:03}": random_vector(source) for i in range(200)})
    for _ in range(5):
        wanted = index._normalised(random_vector(source))
        assert index._Matrix(numpy, stored).nearest(wanted) == index._nearest(as_lists(stored), wanted)


def test_both_ways_rank_the_same_with_examples():
    """Each tool's description first, then 0 to 5 examples; a tool scores the average of the two kinds."""
    source = random.Random(2)
    stored = []
    for i in range(150):
        for _ in range(1 + i % 6):
            stored.append((f"tool{i:03}", index._pack(random_vector(source))))
    for _ in range(5):
        wanted = index._normalised(random_vector(source))
        with_numpy = index._Matrix(numpy, stored).nearest(wanted)
        assert with_numpy == index._nearest(as_lists(stored), wanted)
        assert len(with_numpy) == len(set(with_numpy)) == 50
        some = {"tool003", "tool007", "tool100"}
        assert index._Matrix(numpy, stored).nearest(wanted, some) == index._nearest(as_lists(stored), wanted, some)


@pytest.mark.parametrize("size", [7, 101, 1001])
def test_equal_scores_come_out_in_id_order(size):
    source = random.Random(size)
    same = [random_vector(source) for _ in range(3)]
    stored = rows({f"tool{i:04}": same[i % 3] for i in reversed(range(size))})
    wanted = index._normalised(random_vector(source))
    assert index._Matrix(numpy, stored).nearest(wanted) == index._nearest(as_lists(stored), wanted)


@pytest.fixture
def two_tools(tmp_path, monkeypatch):
    (tmp_path / "toolscout.toml").write_text('[embeddings]\nprovider = "openai"\n')
    (tmp_path / "shop.py").write_text(
        'from toolscout import tool\n\n\n@tool\ndef get_order(order_id: str) -> str:\n    """Look up an order."""\n'
        '    return order_id\n\n\n@tool\ndef refund_order(order_id: str) -> str:\n    """Refund an order."""\n'
        "    return order_id\n")
    monkeypatch.setattr(embeddings, "configured",
                        lambda root: ("fake", lambda texts: [[1.0, float("refund" in t.lower())] for t in texts]))
    assert cli.main(["--root", str(tmp_path), "sync"]) == 0
    assert cli.main(["--root", str(tmp_path), "allow", "shop:get_order", "shop:refund_order"]) == 0
    return tmp_path


def stored_form(root):
    return type(index._catalog(root).vectors)


def test_search_uses_numpy_when_installed(two_tools):
    assert index.search(two_tools, "refund")[0]["id"] == "shop:refund_order"
    assert stored_form(two_tools) is index._Matrix


@pytest.mark.parametrize("error", [ModuleNotFoundError("No module named 'numpy'"), ImportError("DLL load failed")])
def test_search_works_without_numpy(two_tools, monkeypatch, caplog, error):
    original = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "numpy":
            raise error
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    index._catalogs.clear()
    assert index.search(two_tools, "refund")[0]["id"] == "shop:refund_order"
    assert stored_form(two_tools) is list
    # Not installed is normal and silent; installed but broken is worth saying.
    assert ("numpy could not be loaded" in caplog.text) == (type(error) is ImportError)


def test_one_thread_is_asked_for_only_while_numpy_loads(two_tools, monkeypatch):
    for name in index.THREAD_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    seen = []
    monkeypatch.setattr(index, "_numpy", lambda: seen.append(os.environ.get("OPENBLAS_NUM_THREADS")))
    index.use_one_thread(two_tools)
    assert seen == ["1"]
    assert "OPENBLAS_NUM_THREADS" not in os.environ  # tools run by the server do not inherit it


@pytest.mark.parametrize("name", index.THREAD_VARIABLES)
def test_your_own_thread_setting_is_left_alone(two_tools, monkeypatch, name):
    monkeypatch.setenv(name, "4")
    monkeypatch.setattr(index, "_numpy", lambda: pytest.fail("should not load numpy"))
    index.use_one_thread(two_tools)
    assert os.environ[name] == "4"


@pytest.mark.parametrize("settings", ["", '[search]\nprovider = "mine:search"\n[embeddings]\nprovider = "openai"\n'])
def test_numpy_is_not_loaded_when_search_would_not_use_it(tmp_path, monkeypatch, settings):
    (tmp_path / "toolscout.toml").write_text(settings)
    for name in index.THREAD_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(index, "_numpy", lambda: pytest.fail("should not load numpy"))
    index.use_one_thread(tmp_path)


def test_only_the_server_command_limits_threads(two_tools, monkeypatch):
    from toolscout import server

    called = []
    monkeypatch.setattr(index, "use_one_thread", called.append)
    for command in (["list"], ["search", "refund"], ["sync"]):
        assert cli.main(["--root", str(two_tools), *command]) == 0
    assert called == []
    monkeypatch.setattr(server, "build", lambda root: type("Server", (), {"run": lambda self, **kwargs: None})())
    assert cli.main(["--root", str(two_tools), "mcp", "--transport", "stdio"]) == 0
    assert called == [two_tools.resolve()]
