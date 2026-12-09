"""Example requests help search match how people ask, and never change anything else."""

import json

import pytest

from toolscout import cli, config, embeddings, examples, index, registry

CODE = '''
from toolscout import tool


@tool(examples=["my customer paid twice"])
def refund_payment(payment_id: str) -> str:
    """Refund a duplicate payment."""
    return payment_id


@tool
def find_invoice(number: str) -> str:
    """Look up an invoice by its number."""
    return number


@tool
def reset_password(email: str) -> str:
    """Send a password reset link."""
    return email
'''
REFUND, INVOICE, RESET = "billing:refund_payment", "billing:find_invoice", "billing:reset_password"
WRITER = '''
CALLS = []


def write(tool_id, description):
    CALLS.append(tool_id)
    if "reset_password" in tool_id:
        return ["I am locked out of my account", "forgot my login", 42]
    if "find_invoice" in tool_id:
        raise RuntimeError("model is down")
    return ["  where is the bill  ", "where is the bill"]
'''
WORDS = ["paid", "twice", "locked", "bill", "refund", "invoice", "password"]


def fake_vector(text: str) -> list[float]:
    """One dimension per word, so a request matches the texts that share its words."""
    lowered = text.lower()
    return [float(word in lowered) for word in WORDS] + [0.01]


@pytest.fixture
def billing(tmp_path, monkeypatch):
    (tmp_path / "billing.py").write_text(CODE)
    (tmp_path / "writer.py").write_text(WRITER)
    (tmp_path / "toolscout.toml").write_text('[embeddings]\nprovider = "openai"\n')
    monkeypatch.setattr(embeddings, "configured", lambda root: ("fake", lambda texts: [fake_vector(t) for t in texts]))
    assert cli.main(["--root", str(tmp_path), "sync"]) == 0
    assert cli.main(["--root", str(tmp_path), "allow", REFUND, INVOICE, RESET]) == 0
    return tmp_path


def top(root, query):
    return index.search(root, query)[0]["id"]


def test_your_own_examples_are_found_without_a_model(billing):
    assert registry.load(billing)[REFUND]["examples"] == ["my customer paid twice"]
    assert top(billing, "a client paid twice by mistake") == REFUND
    (billing / "toolscout.toml").write_text("")  # keyword search uses them too
    assert top(billing, "paid twice") == REFUND


def test_written_examples_are_used_after_approval_and_failures_are_retried(billing):
    (billing / "toolscout.toml").write_text('[embeddings]\nprovider = "openai"\n[examples]\nprovider = "writer:write"\n')
    assert top(billing, "locked out") != RESET
    assert cli.main(["--root", str(billing), "sync"]) == 0  # writes examples, then embeds them
    stored = json.loads((config.directory(billing) / examples.FILE).read_text())
    assert stored[RESET]["requests"] == ["I am locked out of my account", "forgot my login"]  # 42 is dropped
    assert stored[REFUND]["requests"] == ["where is the bill"]  # tidied and without repeats
    assert INVOICE not in stored  # its writer failed: no examples, tried again next time
    assert top(billing, "locked out") == RESET
    import writer

    writer.CALLS.clear()
    index.prepare(billing)
    assert writer.CALLS == [INVOICE]  # only the one that failed is asked again


def test_examples_are_written_again_when_the_tool_changes(billing):
    (billing / "toolscout.toml").write_text('[examples]\nprovider = "writer:write"\n')
    index.prepare(billing)
    import writer

    writer.CALLS.clear()
    (billing / "billing.py").write_text(CODE.replace("Send a password reset link.", "Email a reset link."))
    cli.main(["--root", str(billing), "sync"])
    cli.main(["--root", str(billing), "allow", RESET])
    assert RESET in writer.CALLS and REFUND not in writer.CALLS  # (the failed one is tried again too)


def test_examples_change_only_the_order(billing):
    (billing / "toolscout.toml").write_text('[examples]\nprovider = "writer:write"\n')
    index.prepare(billing)
    before = registry.load(billing)
    assert all("requests" not in entry for entry in before.values())
    assert {m["id"] for m in index.search(billing, "anything", 20)} == {REFUND, INVOICE, RESET}


def test_examples_are_off_by_default_and_never_sent_unasked(billing, monkeypatch):
    def refuse(*args):
        raise AssertionError("nothing should be sent")

    monkeypatch.setattr(embeddings, "post", refuse)
    assert examples.configured(billing) is None
    assert examples.generate(billing, registry.load(billing)) == 0


def test_a_bad_examples_setting_is_reported(tmp_path):
    (tmp_path / "toolscout.toml").write_text('[examples]\nbase_url = "ftp://x"\n')
    with pytest.raises(config.ToolError, match="examples.base_url"):
        config.load(tmp_path)
