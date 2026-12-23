"""The examples shown in docs/use-cases.md, really run."""

import json
import runpy
import shutil
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from toolscout import registry, review, runner, state
from toolscout.auth import Identity
from toolscout.sdk import Caller

EXAMPLES = Path(__file__).parents[1] / "examples" / "use_cases"


@pytest.fixture
def cases(tmp_path):
    shutil.copytree(EXAMPLES, tmp_path, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.db", "*.json", ".toolscout"))
    runpy.run_path(str(tmp_path / "setup_db.py"), run_name="__main__")
    assert registry.sync(tmp_path)["problems"] == []
    for tool_id in registry.load(tmp_path):
        registry.set_status(tmp_path, tool_id, "approved")
    return tmp_path


def asha(root):
    return Identity(Caller("asha"), "", 0.0)


def ask(root, tool_id, who=None, **arguments):
    """Call a tool, and approve it if it waits. Returns (did it wait, result)."""
    answer = runner.call(root, tool_id, arguments, who)
    if answer["status"] == "done":
        return False, answer["result"]
    return True, runner.approve(root, answer["call_id"])


def test_reports(cases):
    assert ask(cases, "reports:monthly_sales", month="2026-03") == (False, {"orders": 2, "sales": 570.0})
    assert ask(cases, "reports:top_customers", limit=1) == (False, [{"customer": "asha", "spent": 530.0}])


def test_operations(cases):
    assert ask(cases, "operations:feature_flags") == (False, {})
    assert ask(cases, "operations:set_feature_flag", name="new-checkout", on=False) == (True, {"new-checkout": False})
    assert ask(cases, "operations:run_job", name="clear-cache") == (True, "cache cleared")
    assert ask(cases, "operations:run_job", name="rm -rf /") == (True, "No such job. Choose from: clear-cache")
    assert registry.dangerous(cases, registry.load(cases)["operations:run_job"])
    with pytest.raises(registry.ToolError, match="not available"):  # not offered over HTTP
        runner.call(cases, "operations:run_job", {"name": "clear-cache"}, remote=True)


def test_account(cases):
    with pytest.raises(registry.ToolError, match="not available"):
        runner.call(cases, "account:my_orders", {})
    assert [o["id"] for o in ask(cases, "account:my_orders", asha(cases))[1]] == [1, 3]
    assert ask(cases, "account:cancel_my_order", asha(cases), order_id=2) == (True, {"order": 2, "cancelled": False})
    assert ask(cases, "account:cancel_my_order", asha(cases), order_id=3) == (True, {"order": 3, "cancelled": True})


def test_billing(cases, monkeypatch):
    seen = []

    class Billing(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status": "refunded"}')

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Billing) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setenv("BILLING_API", f"http://127.0.0.1:{server.server_address[1]}")
        monkeypatch.setenv("BILLING_KEY", "test")
        answer = runner.call(cases, "billing:refund_payment", {"payment_id": "p1", "reason": "twice"})
        assert answer["status"] == "pending_approval" and seen == []
        assert runner.approve(cases, answer["call_id"]) == {"status": "refunded"}
        server.shutdown()
    assert seen == [("/refunds", {"payment": "p1", "reason": "twice"})]


def test_waiting_calls_on_the_review_page(cases):
    httpd, token = review.server(cases)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{httpd.server_address[1]}/?token={token}"

    def press(call_id, action, by="", secret=token):
        data = urllib.parse.urlencode({"token": secret, "call": call_id, "action": action, "by": by}).encode()
        return urllib.request.urlopen(address, data=data).read().decode()
    try:
        first, second, third = (runner.call(cases, "operations:set_feature_flag", {"name": name, "on": True}, asha(cases))
                                ["call_id"] for name in ("<b>beta</b>", "two", "three"))
        shown = urllib.request.urlopen(address).read().decode()
        assert "Asked by asha" in shown and "&lt;b&gt;beta" in shown and "<b>beta" not in shown
        with pytest.raises(urllib.error.HTTPError, match="403"):
            press(first, "run", secret="wrong")
        assert "ran. Result" in press(first, "run", "raghav")
        assert "No pending call" in press(first, "run", "raghav")  # once only
        assert "denied" in press(second, "deny", "raghav")
        (cases / "toolscout.toml").write_text("[approval]\napprover_must_differ = true\n", encoding="utf-8")
        assert "cannot approve it" in press(third, "run", "asha")
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert [state.get(cases, i)["status"] for i in (first, second, third)] == ["done", "denied", "pending"]
