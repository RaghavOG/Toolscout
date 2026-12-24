"""Your own login, no login, ready-made logins, per-caller limits, dangerous tools and who may approve."""

import asyncio

import pytest
from fastapi import FastAPI
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from test_auth import serving

from toolscout import Caller, Refused, cli, config, logins, readiness, registry, runner, state, web
from toolscout.registry import ToolError

CODE = '''
import shutil

from toolscout import Caller, tool


@tool
def opening_hours() -> str:
    """When the library is open."""
    return "9 to 5"


@tool(roles=["librarian"])
def all_loans(caller: Caller) -> str:
    """Every loan of every member."""
    return f"everything, for {caller.user_id}"


@tool
def remove_folder(path: str) -> str:
    """Delete a folder and everything in it."""
    shutil.rmtree(path)
    return "gone"


@tool(dangerous=True, examples=["send everyone a newsletter", "email all members"])
def mail_everyone(subject: str) -> str:
    """Send an email to every member."""
    return subject


@tool(writes=True)
def renew(loan: int, who: Caller) -> str:
    """Renew a loan."""
    return f"renewed {loan} for {who.user_id}"
'''
OPEN, ALL, REMOVE, MAIL, RENEW = (f"lib:{n}" for n in ("opening_hours", "all_loans", "remove_folder",
                                                       "mail_everyone", "renew"))


@pytest.fixture
def library(tmp_path):
    (tmp_path / "lib.py").write_text(CODE)
    (tmp_path / "toolscout.toml").write_text('[auth]\nmode = "none"\n')
    assert registry.sync(tmp_path)["problems"] == []
    for tool_id in (OPEN, ALL, REMOVE, MAIL, RENEW):
        registry.set_status(tmp_path, tool_id, "approved")
    return tmp_path


def by_header(request):
    """A stand-in for your app's own login: the user is named in a header, roles after a colon."""
    value = request.headers.get("x-test-user", "")
    if value == "crash":
        raise RuntimeError("database is down")
    if value == "banned":
        raise Refused("your account is suspended")
    if not value:
        return None
    user, _, roles = value.partition(":")
    return Caller(user, tuple(filter(None, roles.split(","))))


async def ask(url, tool, arguments, headers=None, key=None):
    transport = StreamableHttpTransport(url, headers=headers or {}, auth=key)
    async with Client(transport) as client:
        result = await client.call_tool(tool, arguments, raise_on_error=False)
    return (True, result.content[0].text) if result.is_error else (False, result.data)


def call(url, tool_id, headers=None, key=None, **arguments):
    return asyncio.run(ask(url, "call_tool", {"tool_id": tool_id, "arguments": arguments}, headers, key))


def search(url, query, headers=None, key=None):
    return asyncio.run(ask(url, "search_tools", {"query": query, "limit": 20}, headers, key))[1]


def mounted(root, **options):
    app = FastAPI()
    web.mount(app, root=root, **options)
    return serving(app)


# --- your own login ---------------------------------------------------------------


def test_your_own_login_decides_who_is_calling(library):
    with mounted(library, authenticate=by_header) as url:
        url += "/"
        ravi = {"x-test-user": "ravi:librarian"}
        assert call(url, ALL, ravi)[1]["result"] == "everything, for ravi"
        assert call(url, ALL, {"x-test-user": "asha:member"})[0]  # no librarian role
        assert ALL not in {m["id"] for m in search(url, "loans", {"x-test-user": "asha"})}
        assert call(url, OPEN, {"x-test-user": "asha"})[1]["result"] == "9 to 5"
        with pytest.raises(Exception, match="401"):
            call(url, OPEN)  # your function returned None
        with pytest.raises(Exception, match="401"):
            call(url, OPEN, {"x-test-user": "banned"})
        with pytest.raises(Exception, match="500"):
            call(url, OPEN, {"x-test-user": "crash"})


def test_your_login_can_be_async_return_a_user_id_or_be_named_in_the_settings(library):
    async def just_a_name(request):
        return request.headers.get("x-test-user") or None

    with mounted(library, authenticate=just_a_name) as url:
        assert call(url + "/", RENEW, {"x-test-user": "asha"}, loan=3)[1]["status"] == "pending_approval"
        assert state.owner(state.pending(library)[0])["user_id"] == "asha"
    (library / "my_login.py").write_text("from test_login import by_header\n")
    (library / "toolscout.toml").write_text('[auth]\nmode = "my_login:by_header"\n')
    with serving(web.standalone(library)) as url:
        assert call(url, ALL, {"x-test-user": "ravi:librarian"})[1]["result"] == "everything, for ravi"


@pytest.mark.parametrize("returned", [Caller(""), Caller("x", "admin"), 42, ["ravi"], Caller("x", (1,))])
def test_a_login_that_returns_nonsense_lets_nobody_in(library, returned):
    with mounted(library, authenticate=lambda request: returned) as url, pytest.raises(Exception, match="401"):
        call(url + "/", OPEN)


def test_a_missing_login_function_stops_the_server_starting(library):
    (library / "toolscout.toml").write_text('[auth]\nmode = "nowhere:login"\n')
    with pytest.raises(ToolError, match="cannot load"):
        web.standalone(library)
    with pytest.raises(ToolError, match="auth.mode"):
        (library / "toolscout.toml").write_text('[auth]\nmode = "open"\n')
        config.load(library)


def test_revoking_a_user_stops_their_waiting_calls_with_your_own_login(library):
    with mounted(library, authenticate=by_header) as url:
        call_id = call(url + "/", RENEW, {"x-test-user": "asha"}, loan=3)[1]["call_id"]
    state.revoke(library, "user:asha")
    with pytest.raises(ToolError, match="revoked"):
        runner.approve(library, call_id)


# --- no login, and ready-made ones ------------------------------------------------------------


def test_no_login_lets_anyone_in_but_only_on_this_computer(library, monkeypatch):
    import uvicorn

    def started(*args, **kwargs):
        raise AssertionError("the server started")

    monkeypatch.setattr(uvicorn, "run", started)
    with serving(web.standalone(library)) as url:
        assert call(url, OPEN)[1]["result"] == "9 to 5"
        assert call(url, ALL)[0]  # nobody is identified, so tools that need a caller stay closed
    (library / "toolscout.toml").write_text('[auth]\nmode = "none"\n[server]\nhost = "0.0.0.0"\n')
    with pytest.raises(ToolError, match="only listens on this computer"):
        web.serve(library)


def test_api_keys(library):
    key = "k" * 30
    login = logins.api_keys({key: Caller("ravi", ("librarian",)), "q" * 30: "asha"})
    with mounted(library, authenticate=login) as url:
        assert call(url + "/", ALL, key=key)[1]["result"] == "everything, for ravi"
        with pytest.raises(Exception, match="401"):
            call(url + "/", OPEN, key="k" * 29 + "x")
    with pytest.raises(ValueError, match="24 characters"):
        logins.api_keys({"short": "asha"})


def test_api_keys_accepts_a_capitalized_authorization_header(library):
    key = "k" * 30
    login = logins.api_keys({key: Caller("ravi", ("librarian",))}, header="Authorization")
    with mounted(library, authenticate=login) as url:
        assert call(url + "/", ALL, {"Authorization": f"Bearer {key}"})[1]["result"] == "everything, for ravi"


def test_a_trusted_header_is_only_believed_from_the_gateway(library):
    gateway = logins.trusted_header("x-user", roles="x-roles")
    with mounted(library, authenticate=gateway) as url:
        headers = {"x-user": "ravi", "x-roles": "librarian, staff"}
        assert call(url + "/", ALL, headers)[1]["result"] == "everything, for ravi"
    elsewhere = logins.trusted_header("x-user", from_addresses=("10.0.0.5",))
    with mounted(library, authenticate=elsewhere) as url, pytest.raises(Exception, match="401"):
        call(url + "/", OPEN, {"x-user": "ravi"})


# --- limits and checks given in code ------------------------------------------------------------


def test_limits_can_differ_per_caller(library):
    (library / "toolscout.toml").write_text("[limits]\ncalls_per_minute = 2\n")

    def limits_for(caller):
        return {"calls_per_minute": 5} if caller and caller.has_role("premium") else None

    with mounted(library, authenticate=by_header, limits_for=limits_for) as url:
        url += "/"
        basic, premium = {"x-test-user": "asha"}, {"x-test-user": "ravi:premium"}
        assert [call(url, OPEN, basic)[0] for _ in range(3)] == [False, False, True]
        assert [call(url, OPEN, premium)[0] for _ in range(6)] == [False] * 5 + [True]


@pytest.mark.parametrize("answer", [{"calls_per_minute": -1}, {"max_request_kb": 1}, "lots", {"calls_per_day": 1.5}])
def test_a_broken_per_caller_limit_refuses(library, answer):
    with mounted(library, authenticate=by_header, limits_for=lambda caller: answer) as url:
        failed, message = call(url + "/", OPEN, {"x-test-user": "asha"})
    assert failed and "Limits could not be checked" in message


def test_middleware_given_in_code_runs_after_the_configured_ones(library):
    seen = []

    def record(request, proceed):
        seen.append((request.action, request.caller.user_id))
        return proceed()

    with mounted(library, authenticate=by_header, middleware=[record]) as url:
        call(url + "/", OPEN, {"x-test-user": "asha"})
    assert seen == [("call", "asha")]
    with pytest.raises(ToolError, match="ordinary function"):
        async def not_allowed(request, proceed):
            return proceed()

        web.mount(FastAPI(), root=library, middleware=[not_allowed])


# --- dangerous tools ----------------------------------------------------------------


def test_dangerous_tools_are_found_and_always_wait(library):
    tools = registry.load(library)
    assert registry.dangerous(library, tools[REMOVE])  # detected: it deletes
    assert registry.dangerous(library, tools[MAIL])  # marked
    assert tools[MAIL]["writes"] and tools[MAIL]["examples"] == ["send everyone a newsletter", "email all members"]
    assert not registry.dangerous(library, tools[RENEW])


def test_dangerous_tools_are_not_offered_over_http_unless_named(library):
    with serving(web.standalone(library)) as url:
        assert {m["id"] for m in search(url, "delete folder email members")}.isdisjoint({REMOVE, MAIL})
        failed, message = call(url, REMOVE, path="x")
        assert failed and message == f"Tool not available: {REMOVE}"
    assert [row["event"] for row in state.history(library)][0] == "refused"
    # Locally they are offered, and wait for a person.
    assert runner.call(library, MAIL, {"subject": "hi"})["status"] == "pending_approval"

    (library / "toolscout.toml").write_text(f'[auth]\nmode = "none"\n[approval]\nremote_dangerous = ["{MAIL}"]\n')
    with serving(web.standalone(library)) as url:
        assert call(url, MAIL, subject="hi")[1]["status"] == "pending_approval"
        assert call(url, REMOVE, path="x")[0]


def test_what_counts_as_dangerous_is_a_setting(library):
    (library / "toolscout.toml").write_text('[auth]\nmode = "none"\n[approval]\ndangerous = []\n')
    assert not registry.dangerous(library, registry.load(library)[REMOVE])
    assert registry.dangerous(library, registry.load(library)[MAIL])  # marked in code: always
    (library / "toolscout.toml").write_text('[approval]\ndangerous = ["explode"]\n')
    with pytest.raises(ToolError, match="unknown effects"):
        config.load(library)


@pytest.mark.parametrize("decorator", ['@tool(dangerous=True, examples="one")', "@tool(examples=[])",
                                       "@tool(examples=[name])", '@tool(example=["x"])'])
def test_badly_written_settings_keep_a_function_out(tmp_path, decorator):
    (tmp_path / "m.py").write_text(f"from toolscout import tool\nname = 'x'\n\n{decorator}\n"
                                   'def f() -> str:\n    """F."""\n    return ""\n')
    assert "m:f" not in registry.load(tmp_path) and registry.sync(tmp_path)["problems"]


# --- who may approve ----------------------------------------------------------------


def test_nobody_approves_their_own_call(library):
    (library / "toolscout.toml").write_text('[auth]\nmode = "none"\n[approval]\napprover_must_differ = true\n')
    with mounted(library, authenticate=by_header) as url:
        call_id = call(url + "/", RENEW, {"x-test-user": "asha"}, loan=3)[1]["call_id"]
    with pytest.raises(ToolError, match="Say who is approving"):
        runner.approve(library, call_id)
    with pytest.raises(ToolError, match="cannot approve it"):
        runner.approve(library, call_id, by="asha")
    assert runner.approve(library, call_id, by="ravi") == "renewed 3 for asha"
    approved = [row for row in state.history(library) if row["event"] == "approved"]
    assert approved[0]["user"] == "ravi"


def test_approve_on_the_command_line_says_who(library, capsys):
    (library / "toolscout.toml").write_text('[auth]\nmode = "none"\n[approval]\napprover_must_differ = true\n')
    with mounted(library, authenticate=by_header) as url:
        call_id = call(url + "/", RENEW, {"x-test-user": "asha"}, loan=1)[1]["call_id"]
    root = ["--root", str(library)]
    assert cli.main([*root, "approve", call_id]) == 1
    assert cli.main([*root, "approve", call_id, "--by", "asha"]) == 1
    assert "cannot approve it" in capsys.readouterr().err
    assert cli.main([*root, "approve", call_id, "--by", "ravi"]) == 0
    assert "renewed 1 for asha" in capsys.readouterr().out


# --- search gives what is needed to call ----------------------------------------------------


def test_search_results_carry_the_parameters(library):
    with mounted(library, authenticate=by_header) as url:
        found = {m["id"]: m for m in search(url + "/", "opening hours renew loan", {"x-test-user": "asha"})}
    assert found[OPEN]["parameters"] == {} and found[OPEN]["required"] == []
    assert found[RENEW]["parameters"] == {"loan": {"type": "integer"}} and found[RENEW]["needs_approval"]
    assert "who" not in found[RENEW]["parameters"]  # filled in by the server, never by the agent


# --- toolscout check ----------------------------------------------------------------


def test_check_lists_what_to_fix(library, monkeypatch):
    found = dict((message.split(":")[0], level) for level, message in readiness.check(library))
    assert found['[auth] mode = "none"'] == "warning"
    assert any("approver_must_differ" in m for _, m in readiness.check(library))
    assert any(f"dangerous tool {REMOVE}" in m for _, m in readiness.check(library))
    (library / "toolscout.toml").write_text('[auth]\nmode = "none"\n[server]\nhost = "0.0.0.0"\n')
    assert ("problem", '[auth] mode = "none": anyone who can reach the server can use every tool it offers.') \
        in readiness.check(library)
    monkeypatch.delenv("TOOLSCOUT_SECRET", raising=False)
    (library / "toolscout.toml").write_text('[auth]\nmode = "signed"\n')
    assert cli.main(["--root", str(library), "check"]) == 1


def test_a_dangerous_tool_waits_even_when_trusted(library):
    (library / "toolscout.toml").write_text(f'[approval]\ntrusted = ["{REMOVE}"]\n')
    registry.sync(library)
    assert registry.load(library)[REMOVE]["writes"]


def test_per_caller_limits_can_be_named_in_the_settings(library):
    (library / "my_limits.py").write_text("def strict(caller):\n    return {'calls_per_minute': 1}\n")
    (library / "toolscout.toml").write_text('[auth]\nmode = "none"\n[limits]\nper_caller = "my_limits:strict"\n')
    with serving(web.standalone(library)) as url:
        assert [call(url, OPEN)[0] for _ in range(2)] == [False, True]
