"""What search keeps in memory, and when it lets go of it."""

import shutil
from pathlib import Path

import pytest

from toolscout import cli, embeddings, index, registry, review

SAMPLE = Path(__file__).parent.parent / "examples" / "shop" / "orders.py"
GET, LIST, REFUND = "orders:get_order", "orders:list_orders", "orders:refund_order"


@pytest.fixture
def shop(tmp_path):
    shutil.copy(SAMPLE, tmp_path / "orders.py")
    registry.sync(tmp_path)
    return tmp_path


@pytest.fixture
def model(monkeypatch):
    """A fake embedding model that records every text it is asked about."""
    seen = []

    def embed(texts):
        seen.extend(texts)
        return [[1.0, float("refund" in text.lower())] for text in texts]

    monkeypatch.setattr(embeddings, "configured", lambda root: ("fake", embed))
    return seen


def allow(root, *ids):
    for tool_id in ids:
        registry.set_status(root, tool_id, "approved")


def found(root, query):
    return [match["id"] for match in index.search(root, query)]


def test_the_tool_list_is_read_only_when_it_changes(shop, model, monkeypatch):
    allow(shop, GET)
    reads = []
    original = registry.load
    monkeypatch.setattr(registry, "load", lambda root: reads.append(1) or original(root))
    for query in ("one", "two", "three"):
        index.search(shop, query)
    assert len(reads) == 1
    monkeypatch.setattr(registry, "load", original)
    allow(shop, REFUND)  # another terminal approving a tool
    assert REFUND in found(shop, "refund")
    registry.set_status(shop, REFUND, "blocked")
    assert REFUND not in found(shop, "refund")


def test_a_request_worded_the_same_is_not_embedded_twice(shop, model):
    allow(shop, GET, REFUND)
    first = found(shop, "refund it")
    model.clear()
    assert found(shop, "refund it") == first
    assert model == []


def test_query_cache_can_be_off_and_has_a_size(shop, model):
    allow(shop, GET)
    (shop / "toolscout.toml").write_text("[search]\nquery_cache = 0\n")
    index.search(shop, "a")
    model.clear()
    index.search(shop, "a")
    assert model == ["a"]
    (shop / "toolscout.toml").write_text("[search]\nquery_cache = 1\n")
    for query in ("a", "b", "a"):
        index.search(shop, query)
    assert model[1:] == ["a", "b", "a"]


def test_only_reworded_tools_are_embedded_again(shop, model):
    allow(shop, GET, LIST, REFUND)
    index.search(shop, "x")
    tools = registry.load(shop)
    tools[GET]["description"] = "Look up one order."
    registry.save(shop, tools)
    model.clear()
    assert index.prepare(shop) == 1
    assert len(model) == 1 and "Look up one order." in model[0]


def test_cached_and_uncached_search_rank_the_same(shop, model, tmp_path):
    import sqlite3

    allow(shop, GET, LIST, REFUND)
    approved = {i: t for i, t in registry.load(shop).items() if t["status"] == "approved"}
    db = sqlite3.connect(tmp_path / "other.db")
    try:
        assert found(shop, "refund") == index._vector_ranking(db, shop, approved, "refund")
    finally:
        db.close()


def test_allow_and_sync_embed_so_the_first_search_does_not(shop, model, capsys):
    assert cli.main(["--root", str(shop), "allow", GET, REFUND]) == 0
    assert "embedded 2 tool(s)" in capsys.readouterr().out
    model.clear()
    index.search(shop, "refund")
    assert model == ["refund"]
    assert cli.main(["--root", str(shop), "sync", "--check"]) == 0
    assert model == ["refund"]  # a check sends nothing


def test_pending_tools_are_never_sent_to_the_model(shop, model):
    assert cli.main(["--root", str(shop), "sync"]) == 0
    assert model == []


def test_approving_on_the_review_page_embeds(shop, model):
    entry = registry.load(shop)[GET]
    review.decide(shop, GET, "approved", review.fingerprint(entry))
    assert len(model) == 1


def test_a_model_that_is_down_does_not_undo_approval_and_is_retried_later(shop, monkeypatch, capsys):
    calls = []

    def down(texts):
        calls.append(texts)
        raise embeddings.EmbeddingError("no network")

    monkeypatch.setattr(embeddings, "configured", lambda root: ("down", down))
    assert cli.main(["--root", str(shop), "allow", REFUND]) == 0
    assert registry.load(shop)[REFUND]["status"] == "approved"
    assert "not prepared" in capsys.readouterr().err
    assert found(shop, "refund") == [REFUND]  # keywords
    assert len(calls) == 1  # not asked again straight away
    later = index.time.monotonic() + index.RETRY_SECONDS + 1
    monkeypatch.setattr(index.time, "monotonic", lambda: later)
    index.search(shop, "refund")
    assert len(calls) == 2
