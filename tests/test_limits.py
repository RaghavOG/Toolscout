"""Rate, size and concurrency limits, and your own checks around requests."""

import asyncio
import threading
import time

import pytest
from fastmcp import Client
from starlette.testclient import TestClient
from test_auth import SECRET, ask, serving, token

from toolscout import auth, config, limits, registry, state, web
from toolscout.registry import ToolError
from toolscout.server import build

CODE = '''
import time

from toolscout import tool


@tool
def hello(name: str) -> str:
    """Say hello."""
    return f"hello {name}"


@tool
def slow(seconds: float) -> str:
    """Take a while."""
    time.sleep(seconds)
    return "done"


@tool
def broken() -> str:
    """Always fails."""
    raise ValueError("no")


@tool(writes=True)
def change(value: str) -> str:
    """Change something."""
    return value
'''
HELLO, SLOW, BROKEN, CHANGE = "m:hello", "m:slow", "m:broken", "m:change"
KEY = "s" * 32


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("TOOLSCOUT_SECRET", SECRET)
    monkeypatch.setenv("TOOLSCOUT_TOKEN", KEY)
    (tmp_path / "m.py").write_text(CODE)
    registry.sync(tmp_path)
    for tool_id in (HELLO, SLOW, BROKEN, CHANGE):
        registry.set_status(tmp_path, tool_id, "approved")
    return tmp_path


def settings(root, text):
    (root / "toolscout.toml").write_text(text)


def call(url, key, tool_id=HELLO, **arguments):
    arguments = arguments or ({"name": "a"} if tool_id == HELLO else {})
    return asyncio.run(ask(url, key, "call_tool", {"tool_id": tool_id, "arguments": arguments}))


def local(root, tool, arguments):
    """The same request over a local connection, as stdio does."""

    async def go():
        async with Client(build(root)) as client:
            result = await client.call_tool(tool, arguments, raise_on_error=False)
        return (True, result.content[0].text) if result.is_error else (False, result.data)

    return asyncio.run(go())


# --- counting -------------------------------------------------------------------


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_counting_is_exact_over_any_stretch_of_time():
    clock = Clock()
    counts = limits.MemoryCounts(clock=clock)
    rules = [(3, 60)]
    assert [counts.take("a", rules) for _ in range(3)] == [0, 0, 0]
    assert counts.take("a", rules) == 60
    clock.now += 59
    assert counts.take("a", rules) == pytest.approx(1)  # refused requests were not counted
    clock.now += 1.1
    assert counts.take("a", rules) == 0
    assert counts.take("b", rules) == 0  # everyone has their own count


def test_the_daily_rule_holds_after_the_minute_has_passed():
    clock = Clock()
    counts = limits.MemoryCounts(clock=clock)
    rules = [(2, 60), (3, 86400)]
    assert counts.take("a", rules) == counts.take("a", rules) == 0
    clock.now += 61
    assert counts.take("a", rules) == 0
    clock.now += 61
    assert counts.take("a", rules) == pytest.approx(86400 - 122)
    assert len(counts.seen["a"]) == 3  # nothing older than the longest rule is kept


def test_a_lowered_limit_applies_to_what_was_already_counted():
    clock = Clock()
    counts = limits.MemoryCounts(clock=clock)
    for _ in range(5):
        counts.take("a", [(10, 60)])
        clock.now += 1
    assert counts.take("a", [(2, 60)]) == pytest.approx(58)  # until only one of the five is left


# --- over HTTP ------------------------------------------------------------------


def test_each_user_has_their_own_count_and_a_new_token_does_not_reset_it(project):
    settings(project, '[auth]\nmode = "signed"\n[limits]\ncalls_per_minute = 3\n')
    asha, ravi = token(project, "asha"), token(project, "ravi")
    with serving(web.standalone(project)) as url:
        assert not any(call(url, asha)[0] for _ in range(3))
        for key in (asha, token(project, "asha")):
            failed, message = call(url, key)
            assert failed and message.startswith("Too many requests. Try again in ")
        # Search, load and status are counted too.
        assert asyncio.run(ask(url, asha, "search_tools", {"query": "hello"}))[0]
        assert not call(url, ravi)[0]


def test_everyone_on_the_shared_token_shares_one_count(project):
    settings(project, "[limits]\ncalls_per_minute = 2\n")
    with serving(web.standalone(project)) as url:
        assert [call(url, KEY)[0] for _ in range(3)] == [False, False, True]


def test_zero_switches_a_limit_off(project):
    settings(project, "[limits]\ncalls_per_minute = 0\ncalls_per_day = 0\nconcurrent_calls = 0\nmax_request_kb = 0\n")
    with serving(web.standalone(project)) as url:
        assert not any(call(url, KEY)[0] for _ in range(5))
        assert not call(url, KEY, HELLO, name="x" * 90_000)[0]  # over the usual 64 KB


def test_a_local_connection_is_not_limited(project):
    settings(project, "[limits]\ncalls_per_minute = 1\n")
    assert not any(local(project, "search_tools", {"query": "hello"})[0] for _ in range(3))


def test_only_so_many_calls_run_at_once(project):
    settings(project, '[auth]\nmode = "signed"\n[limits]\nconcurrent_calls = 1\n')
    asha, ravi = token(project, "asha"), token(project, "ravi")
    with serving(web.standalone(project)) as url:
        first: list = []
        thread = threading.Thread(target=lambda: first.append(call(url, asha, SLOW, seconds=4)))
        thread.start()
        deadline = time.time() + 20
        while ("started", SLOW) not in [(row["event"], row["tool_id"]) for row in state.history(project)]:
            assert time.time() < deadline
            time.sleep(0.05)
        failed, message = call(url, asha)
        assert failed and "calls are running" in message
        assert not call(url, ravi)[0]  # someone else's places are their own
        assert not asyncio.run(ask(url, asha, "search_tools", {"query": "hello"}))[0]  # only running tools
        thread.join(timeout=30)
        assert first[0][1]["result"] == "done"
        assert not call(url, asha)[0]
        assert call(url, asha, BROKEN)[0]  # a failing tool gives its place back
        assert not call(url, asha)[0]


def initialize(size=0):
    return {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t" + "x" * size, "version": "1"}}}


def test_large_requests_are_turned_away(project):
    settings(project, "[limits]\nmax_request_kb = 2\n")
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    allowed = {**headers, "Authorization": f"Bearer {KEY}"}
    with TestClient(web.standalone(project), base_url="http://127.0.0.1") as client:
        assert client.post("/mcp", json=initialize(), headers=allowed).status_code == 200
        assert client.post("/mcp", json=initialize(3000), headers=allowed).status_code == 413

        def in_pieces():  # no Content-Length to go by
            for _ in range(10):
                yield b"x" * 500

        assert client.post("/mcp", content=in_pieces(), headers=allowed).status_code == 413
        # Without a token nothing is read at all.
        assert client.post("/mcp", json=initialize(3000), headers=headers).status_code == 401


def test_a_request_just_under_the_limit_arrives_whole(project):
    settings(project, "[limits]\nmax_request_kb = 8\n")
    with serving(web.standalone(project)) as url:
        assert call(url, KEY, HELLO, name="y" * 6000)[1]["result"] == "hello " + "y" * 6000


COUNTS = '''
asked = []


class Shared:
    def __init__(self, root):
        pass

    def take(self, key, rules):
        asked.append((key, rules))
        return 7.2 if len(asked) > 1 else 0


class Down(Shared):
    def take(self, key, rules):
        raise OSError("redis password=hunter2")


class Wrong:
    def __init__(self, root):
        pass
'''


def test_your_own_counting_backend(project):
    (project / "counting.py").write_text(COUNTS)
    settings(project, '[auth]\nmode = "signed"\n[limits]\nbackend = "counting:Shared"\n')
    with serving(web.standalone(project)) as url:
        key = token(project, "asha")
        assert not call(url, key)[0]
        assert call(url, key) == (True, "Too many requests. Try again in 8 seconds.")
    asked = config.plugin(project, "counting:asked")
    assert asked[0] == ("user:asha", [(60, 60), (2000, 86400)])


def test_a_counting_backend_that_is_down_lets_nobody_through(project):
    (project / "counting.py").write_text(COUNTS)
    settings(project, '[limits]\nbackend = "counting:Down"\n')
    with serving(web.standalone(project)) as url:
        assert call(url, KEY) == (True, "Limits could not be checked. Try again later.")
    assert state.history(project) == []


@pytest.mark.parametrize("name", ["counting:Wrong", "counting:Nothing", "nowhere:Shared"])
def test_a_wrong_backend_stops_the_server_starting(project, name):
    (project / "counting.py").write_text(COUNTS)
    settings(project, f'[limits]\nbackend = "{name}"\n')
    with pytest.raises(ToolError):
        build(project)


def test_negative_limits_are_mistakes(project):
    settings(project, "[limits]\ncalls_per_minute = -1\n")
    with pytest.raises(ToolError):
        config.load(project)


# --- your own checks ------------------------------------------------------------


CHECKS = '''
from toolscout import Refused

seen = []


def record(request, proceed):
    user = request.caller.user_id if request.caller else None
    seen.append(("before", request.action, user, request.tool_id, dict(request.arguments)))
    result = proceed()
    seen.append(("after", request.action))
    return result


def closed(request, proceed):
    if request.action == "call":
        raise Refused("The office is closed.")
    return proceed()


def crash(request, proceed):
    raise KeyError("db password=hunter2")


def meddle(request, proceed):
    request.arguments["value"] = "changed by the check"
    request.arguments.clear()
    return proceed()


def twice(request, proceed):
    proceed()
    return proceed()


def redact(request, proceed):
    result = proceed()
    return {**result, "result": "***"} if request.action == "call" else result


async def waits(request, proceed):
    return proceed()


not_a_function = 3
'''


@pytest.fixture
def checks(project):
    (project / "checks.py").write_text(CHECKS)

    def use(*names):
        listed = ", ".join(f'"checks:{name}"' for name in names)
        settings(project, f"[middleware]\nuse = [{listed}]\n")
        return project

    return use


def change(root, value="x"):
    return local(root, "call_tool", {"tool_id": CHANGE, "arguments": {"value": value}})


def seen(root):
    return config.plugin(root, "checks:seen")


def test_checks_see_every_request_and_who_made_it(checks):
    root = checks("record")
    settings(root, '[auth]\nmode = "signed"\n[middleware]\nuse = ["checks:record"]\n')
    seen_before = len(seen(root))
    with serving(web.standalone(root)) as url:
        key = token(root, "asha")
        asyncio.run(ask(url, key, "search_tools", {"query": "hello"}))
        asyncio.run(ask(url, key, "load_tool", {"tool_id": HELLO}))
        call(url, key)
        asyncio.run(ask(url, key, "get_call", {"call_id": "nothing"}))
    new = seen(root)[seen_before:]
    assert [entry[1] for entry in new if entry[0] == "before"] == ["search", "load", "call", "status"]
    assert ("before", "call", "asha", HELLO, {"name": "a"}) in new
    assert [entry[1] for entry in new if entry[0] == "after"] == ["search", "load", "call"]  # status raised


def test_a_check_can_refuse_and_then_nothing_happens(checks):
    root = checks("record", "closed")
    assert change(root) == (True, "The office is closed.")
    assert state.pending(root) == [] and state.history(root) == []
    assert not local(root, "search_tools", {"query": "hello"})[0]


def test_the_first_listed_check_is_outermost(checks):
    root = checks("closed", "record")
    start = len(seen(root))
    change(root)
    assert seen(root)[start:] == []


def test_a_failing_check_refuses_without_telling_the_agent_why(checks, caplog):
    root = checks("crash")
    assert change(root) == (True, "The server could not handle this request.")
    assert state.pending(root) == []
    assert "hunter2" in caplog.text  # the owner can still find out


def test_a_check_cannot_change_what_runs(checks):
    root = checks("meddle")
    assert not change(root, "as sent")[0]
    assert state.pending(root)[0]["arguments"] == '{"value": "as sent"}'


def test_proceeding_twice_does_not_queue_twice(checks):
    root = checks("twice")
    assert change(root)[0]
    assert len(state.pending(root)) == 1


def test_a_check_may_alter_the_answer(checks):
    root = checks("redact")
    assert local(root, "call_tool", {"tool_id": HELLO, "arguments": {"name": "a"}})[1]["result"] == "***"


def test_checks_cannot_open_what_toolscout_closes(checks):
    root = checks("record")
    registry.set_status(root, HELLO, "blocked")
    assert local(root, "call_tool", {"tool_id": HELLO, "arguments": {"name": "a"}}) == (
        True, f"Tool not available: {HELLO}")


@pytest.mark.parametrize("name", ["waits", "not_a_function", "missing"])
def test_a_wrong_check_stops_the_server_starting(checks, name):
    root = checks(name)
    with pytest.raises(ToolError):
        build(root)


def test_checks_run_after_the_limits(checks):
    root = checks("record")
    settings(root, '[limits]\ncalls_per_minute = 1\n[middleware]\nuse = ["checks:record"]\n')
    start = len(seen(root))
    with serving(web.standalone(root)) as url:
        call(url, KEY)
        assert call(url, KEY)[1].startswith("Too many requests")
    assert len([entry for entry in seen(root)[start:] if entry[0] == "before"]) == 1


def test_revoked_users_never_reach_a_check(checks):
    root = checks("record")
    settings(root, '[auth]\nmode = "signed"\n[middleware]\nuse = ["checks:record"]\n')
    key = token(root, "asha")
    auth.revoke(root, user="asha")
    start = len(seen(root))
    with serving(web.standalone(root)) as url:
        with pytest.raises(Exception, match="401"):
            call(url, key)
    assert seen(root)[start:] == []
