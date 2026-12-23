"""Signed tokens, roles, the caller parameter and private results, mostly seen from an attacker's side."""

import asyncio
import base64
import json
import os
import socket
import sqlite3
import threading
import time
from contextlib import contextmanager

import jwt
import pytest
import uvicorn
from fastapi import FastAPI
from fastmcp import Client
from starlette.testclient import TestClient

from toolscout import auth, cli, config, embeddings, index, registry, review, runner, state, web
from toolscout.registry import ToolError
from toolscout.server import build

SECRET = "test-signing-secret-" + "x" * 40
CODE = '''
import os

from toolscout import Caller, tool


@tool
def opening_hours() -> str:
    """When the library is open."""
    return "9 to 5"


@tool(roles=["member"])
def my_loans(caller: Caller) -> dict:
    """The loans of whoever is asking."""
    return {"user": caller.user_id, "roles": list(caller.roles)}


@tool(roles=["librarian"])
def all_loans() -> str:
    """Every loan of every member."""
    return "everything"


@tool(writes=True, roles=["member", "librarian"])
def renew_loan(loan: int, who: Caller) -> str:
    """Renew a loan."""
    return f"loan {loan} renewed for {who.user_id}"


@tool
def whoami_without_roles(caller: Caller) -> str:
    """Say who is asking."""
    return caller.user_id


@tool
def secrets_seen() -> list:
    """What tool code can read."""
    return [os.environ.get(name) for name in ("TOOLSCOUT_SECRET", "OTHER_SECRET")]
'''
OPEN, MINE, ALL, RENEW, WHO, ENV = (f"lib:{n}" for n in (
    "opening_hours", "my_loans", "all_loans", "renew_loan", "whoami_without_roles", "secrets_seen"))


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("TOOLSCOUT_SECRET", SECRET)
    (tmp_path / "lib.py").write_text(CODE)
    (tmp_path / "toolscout.toml").write_text('[auth]\nmode = "signed"\n')
    report = registry.sync(tmp_path)
    assert report["problems"] == []
    for tool_id in (OPEN, MINE, ALL, RENEW, WHO, ENV):
        registry.set_status(tmp_path, tool_id, "approved")
    return tmp_path


def token(root, user, *roles, lifetime=600):
    return auth.issue(root, user, list(roles), lifetime)[0]


def identity(root, user, *roles):
    return auth.verify(root, token(root, user, *roles))


# --- the tokens themselves ---------------------------------------------------


def encode(part: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=").decode()


def test_a_good_token_says_who_it_is(library):
    who = identity(library, "asha", "member")
    assert (who.caller.user_id, who.caller.roles) == ("asha", ("member",))
    assert who.caller.has_role("member") and not who.caller.has_role("librarian")


def test_changed_forged_or_stale_tokens_are_refused(library):
    good = token(library, "asha", "member")
    header, body, signature = good.split(".")
    claims = jwt.decode(good, options={"verify_signature": False})
    now = time.time()
    bad = {
        "more roles, same signature": f"{header}.{encode({**claims, 'roles': ['librarian']})}.{signature}",
        "no signature": f"{header}.{body}.",
        "alg none": f"{encode({'alg': 'none', 'typ': 'JWT'})}.{encode(claims)}.",
        "another secret": jwt.encode(claims, "y" * 48, algorithm="HS256"),
        "another algorithm": jwt.encode(claims, SECRET * 2, algorithm="HS512"),
        "expired": jwt.encode({**claims, "iat": now - 900, "exp": now - 300}, SECRET, algorithm="HS256"),
        "never expires": jwt.encode({k: v for k, v in claims.items() if k != "exp"}, SECRET, algorithm="HS256"),
        "made for something else": jwt.encode({**claims, "aud": "billing"}, SECRET, algorithm="HS256"),
        "no id": jwt.encode({k: v for k, v in claims.items() if k != "jti"}, SECRET, algorithm="HS256"),
        "roles not a list": jwt.encode({**claims, "roles": "librarian"}, SECRET, algorithm="HS256"),
        "empty user": jwt.encode({**claims, "sub": ""}, SECRET, algorithm="HS256"),
        "nonsense": "not.a.token",
        "nothing": "",
    }
    assert auth.verify(library, good) is not None
    assert {name for name, value in bad.items() if auth.verify(library, value) is not None} == set()


def test_revoking_one_token_or_one_user(library):
    first, first_id = auth.issue(library, "asha", ["member"], 600)
    second = token(library, "asha", "member")
    other = token(library, "ravi", "member")
    auth.revoke(library, token_id=first_id)
    assert auth.verify(library, first) is None and auth.verify(library, second) is not None
    auth.revoke(library, user="asha")
    assert auth.verify(library, second) is None and auth.verify(library, other) is not None
    time.sleep(0.05)
    assert auth.verify(library, token(library, "asha", "member")) is not None  # a fresh one works


@pytest.mark.parametrize("secret", ["", "short", "x" * 31])
def test_a_weak_or_missing_secret_stops_everything(library, monkeypatch, secret):
    monkeypatch.setenv("TOOLSCOUT_SECRET", secret)
    with pytest.raises(ToolError):
        token(library, "asha")
    with pytest.raises(RuntimeError):
        web.standalone(library)


@pytest.mark.parametrize("user, roles", [("", []), (" asha", []), ("a\x1b[2J", []), ("asha", ["a b"]), ("asha", [""])])
def test_odd_names_are_not_put_into_tokens(library, user, roles):
    with pytest.raises(ToolError):
        auth.issue(library, user, roles, 600)


@pytest.mark.parametrize("text", ["", "30", "d", "-1d", "0m", "400d", "1y", "1.5h"])
def test_lifetimes_must_be_sensible(text):
    with pytest.raises(ToolError):
        auth.seconds(text)
    assert auth.seconds("30d") == 30 * 24 * 3600


# --- reading the code ----------------------------------------------------------


def test_the_agent_never_sees_the_caller_parameter(library):
    entry = registry.load(library)[RENEW]
    assert list(entry["parameters"]["properties"]) == ["loan"] and entry["caller"] == "who"
    assert entry["roles"] == ["librarian", "member"]
    assert "roles" not in registry.load(library)[OPEN] and "caller" not in registry.load(library)[OPEN]


@pytest.mark.parametrize("decorator", [
    '@tool(role=["admin"])', "@tool(roles=[])", "@tool(roles=ADMINS)", '@tool(roles="admin")',
    '@tool(roles=["admin", 1])', "@tool(**SETTINGS)", '@tool(None, roles=["admin"])', '@tool\n@tool(roles=["admin"])',
])
def test_settings_that_cannot_be_read_close_the_tool(tmp_path, decorator):
    (tmp_path / "m.py").write_text(f"from toolscout import tool\n\n{decorator}\ndef wipe():\n    pass\n")
    report = registry.sync(tmp_path)
    assert report["problems"] and registry.load(tmp_path) == {}


def test_breaking_the_roles_of_an_approved_tool_switches_it_off(library):
    path = library / "lib.py"
    path.write_text(path.read_text().replace('@tool(roles=["librarian"])', "@tool(roles=STAFF)"))
    registry.sync(library)
    assert registry.load(library)[ALL]["status"] == "pending"


def test_removing_roles_needs_a_new_approval(library):
    path = library / "lib.py"
    path.write_text(path.read_text().replace('@tool(roles=["librarian"])', "@tool"))
    with pytest.raises(ToolError, match="changed since approval"):
        registry.approved(library, ALL)
    registry.sync(library)
    assert registry.load(library)[ALL]["status"] == "pending"


def test_two_caller_parameters_are_refused(tmp_path):
    (tmp_path / "m.py").write_text(
        "from toolscout import Caller, tool\n\n@tool\ndef f(a: Caller, b: Caller):\n    pass\n")
    assert "only one parameter" in registry.sync(tmp_path)["problems"][0]


# --- without an identity ------------------------------------------------------


def test_nobody_identified_means_restricted_tools_are_closed(library):
    async def over_a_local_connection():
        async with Client(build(library)) as client:
            found = (await client.call_tool("search_tools", {"query": "loans library open", "limit": 20})).data
            errors = []
            for tool_id in (MINE, ALL, WHO):
                for name, extra in (("load_tool", {}), ("call_tool", {"arguments": {}})):
                    result = await client.call_tool(name, {"tool_id": tool_id, **extra}, raise_on_error=False)
                    errors.append(result.is_error and "not available" in result.content[0].text)
            return [m["id"] for m in found], errors

    found, errors = asyncio.run(over_a_local_connection())
    assert sorted(found) == [OPEN, ENV] and all(errors)  # the two anyone may use
    with pytest.raises(ToolError, match="not available"):
        runner.call(library, MINE, {})


def test_the_signing_secret_is_hidden_from_tools(library, monkeypatch):
    (library / "toolscout.toml").write_text('[auth]\nmode = "signed"\nsecret_env = "OTHER_SECRET"\n')
    monkeypatch.setenv("OTHER_SECRET", SECRET)
    assert runner.call(library, ENV, {})["result"] == [None, None]
    if os.name == "nt":  # there, a setting written in other capitals names the same variable
        (library / "toolscout.toml").write_text('[auth]\nmode = "signed"\nsecret_env = "other_secret"\n')
        assert runner.call(library, ENV, {})["result"] == [None, None]


# --- over real HTTP -------------------------------------------------------------


@contextmanager
def serving(app):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 20
        while not server.started:
            assert time.time() < deadline and thread.is_alive(), "server did not start"
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(timeout=20)


async def ask(url, key, tool, arguments):
    """(failed?, answer) for one MCP tool call made with this token."""
    async with Client(url, auth=key) as client:
        result = await client.call_tool(tool, arguments, raise_on_error=False)
    return (True, result.content[0].text) if result.is_error else (False, result.data)


def run_tool(url, key, tool_id, **arguments):
    return asyncio.run(ask(url, key, "call_tool", {"tool_id": tool_id, "arguments": arguments}))


def test_each_user_gets_only_what_is_theirs(library):
    asha, ravi = token(library, "asha", "member"), token(library, "ravi", "librarian")
    with serving(web.standalone(library)) as url:
        def search(key):
            found = asyncio.run(ask(url, key, "search_tools", {"query": "loans library open", "limit": 20}))[1]
            return {m["id"] for m in found}

        assert MINE in search(asha) and ALL not in search(asha)
        assert ALL in search(ravi) and MINE not in search(ravi)

        # A forbidden tool and one that does not exist look the same.
        for name, extra in (("load_tool", {}), ("call_tool", {"arguments": {}})):
            forbidden = asyncio.run(ask(url, asha, name, {"tool_id": ALL, **extra}))
            missing = asyncio.run(ask(url, asha, name, {"tool_id": "lib:nothing", **extra}))
            assert forbidden[0] and forbidden[1].replace(ALL, "?") == missing[1].replace("lib:nothing", "?")
        assert run_tool(url, ravi, ALL)[1]["result"] == "everything"

        assert run_tool(url, asha, MINE)[1]["result"] == {"user": "asha", "roles": ["member"]}
        # The agent cannot say who it is.
        for name in ("caller", "who"):
            failed, message = run_tool(url, asha, MINE, **{name: {"user_id": "ravi", "roles": ["librarian"]}})
            assert failed and "Unknown" in message

    refused = [(r["tool_id"], r["user"]) for r in state.history(library) if r["event"] == "refused"]
    assert refused == [(ALL, "asha")]


def test_many_callers_at_once_never_swap_identities(library):
    keys = {f"user{n}": token(library, f"user{n}", "member") for n in range(6)}
    with serving(web.standalone(library)) as url:
        async def everyone():
            return await asyncio.gather(*(ask(url, key, "call_tool", {"tool_id": WHO, "arguments": {}})
                                          for key in list(keys.values()) * 3))

        answers = [answer["result"] for failed, answer in asyncio.run(everyone()) if not failed]
    assert answers == list(keys) * 3


def test_a_call_waiting_for_approval_belongs_to_whoever_asked(library, capsys):
    asha, ravi = token(library, "asha", "member"), token(library, "ravi", "librarian")
    with serving(web.standalone(library)) as url:
        call_id = run_tool(url, asha, RENEW, loan=7)[1]["call_id"]
        for key in (ravi, token(library, "someone", "member")):
            failed, message = asyncio.run(ask(url, key, "get_call", {"call_id": call_id}))
            assert failed and message == f"Unknown call: {call_id}"
        assert asyncio.run(ask(url, asha, "get_call", {"call_id": call_id}))[1]["status"] == "pending"

        assert cli.main(["--root", str(library), "pending"]) == 0
        assert "asked by asha" in capsys.readouterr().out
        assert runner.approve(library, call_id) == "loan 7 renewed for asha"

        assert asyncio.run(ask(url, asha, "get_call", {"call_id": call_id}))[1]["result"] == "loan 7 renewed for asha"
        # A new token for the same person still reads it.
        again = token(library, "asha", "member")
        assert asyncio.run(ask(url, again, "get_call", {"call_id": call_id}))[1]["status"] == "done"
        failed, _ = asyncio.run(ask(url, ravi, "get_call", {"call_id": call_id}))
        assert failed
    # Neither a local connection nor the shared token can read it either.
    with pytest.raises(ToolError, match="Unknown call"):
        runner.status(library, call_id)


def test_revoked_access_ends_at_once_and_cancels_waiting_calls(library):
    key, key_id = auth.issue(library, "asha", ["member"], 600)
    with serving(web.standalone(library)) as url:
        call_id = run_tool(url, key, RENEW, loan=7)[1]["call_id"]
        assert cli.main(["--root", str(library), "token", "revoke", "--id", key_id]) == 0
        with pytest.raises(Exception, match="401"):
            run_tool(url, key, OPEN)
    with pytest.raises(ToolError, match="revoked"):
        runner.approve(library, call_id)
    assert state.get(library, call_id)["status"] == "failed"


def test_no_session_is_kept_and_the_shared_token_does_not_work(library, monkeypatch):
    monkeypatch.setenv("TOOLSCOUT_TOKEN", "s" * 32)
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    accept = {"Accept": "application/json, text/event-stream"}
    with TestClient(web.standalone(library), base_url="http://127.0.0.1") as client:
        def post(authorization):
            return client.post("/mcp", json=hello, headers={**accept, "Authorization": authorization})

        assert post("Bearer " + "s" * 32).status_code == 401
        assert post("Basic " + token(library, "asha")).status_code == 401
        good = post("Bearer " + token(library, "asha"))
        assert good.status_code == 200 and "mcp-session-id" not in good.headers


def test_mounted_in_your_own_app(library):
    app = FastAPI()
    web.mount(app, root=library)
    with serving(app) as url:
        assert run_tool(url + "/", token(library, "asha", "member"), MINE)[1]["result"]["user"] == "asha"
        with pytest.raises(Exception, match="401"):
            run_tool(url + "/", "x" * 40, MINE)


def test_with_a_shared_token_restricted_tools_stay_closed(library, monkeypatch):
    (library / "toolscout.toml").write_text("")
    monkeypatch.setenv("TOOLSCOUT_TOKEN", "s" * 32)
    with serving(web.standalone(library)) as url:
        assert run_tool(url, "s" * 32, MINE)[0] and run_tool(url, "s" * 32, ALL)[0]
        assert run_tool(url, "s" * 32, OPEN)[1]["result"] == "9 to 5"


# --- search, storage, commands --------------------------------------------------


@pytest.mark.parametrize("vectors", ["none", "numpy", "lists"])
def test_hidden_tools_do_not_crowd_out_permitted_ones(tmp_path, monkeypatch, vectors):
    hidden = "\n".join(f'@tool(roles=["staff"])\ndef report_{n:02}():\n    """Report report report."""\n'
                       for n in range(60))
    (tmp_path / "m.py").write_text(
        f'from toolscout import tool\n\n{hidden}\n@tool\ndef zz_public():\n    """A report for anyone."""\n')
    registry.sync(tmp_path)
    for tool_id in registry.load(tmp_path):
        registry.set_status(tmp_path, tool_id, "approved")
    if vectors != "none":
        monkeypatch.setattr(embeddings, "configured", lambda root: (
            "fake", lambda texts: [[1.0, 0.0] if "zz public" not in t else [0.5, 0.5] for t in texts]))
    if vectors == "lists":
        monkeypatch.setattr(index, "_numpy", lambda: None)
    allow = lambda entry: registry.may_use(entry, None)  # noqa: E731
    assert [m["id"] for m in index.search(tmp_path, "report", allow=allow)] == ["m:zz_public"]
    assert index.search(tmp_path, "report", allow=lambda entry: False) == []
    assert len(index.search(tmp_path, "report", 20)) == 20  # the owner's own search is not filtered


def test_what_your_own_search_returns_is_filtered_too(library):
    (library / "finder.py").write_text(
        "seen = []\n\ndef search(query, tools, limit):\n    seen.append((len(tools), limit))\n"
        f"    return ['{ALL}', '{OPEN}']\n")
    (library / "toolscout.toml").write_text('search = "finder:search"\n')
    found = index.search(library, "x", allow=lambda entry: registry.may_use(entry, None))
    assert [m["id"] for m in found] == [OPEN]
    index.search(library, "x")
    # Always the whole list, so a backend does not drop tools from its index when one user searches.
    assert config.plugin(library, "finder:seen") == [(6, 6), (6, 50)]


def test_a_database_from_before_tokens_is_upgraded(tmp_path):
    (tmp_path / ".toolscout").mkdir()
    db = sqlite3.connect(tmp_path / ".toolscout" / "state.db")
    db.executescript("CREATE TABLE calls (id TEXT PRIMARY KEY, tool_id TEXT, arguments TEXT, code TEXT, status TEXT,"
                     " answer TEXT, created REAL); CREATE TABLE audit (at REAL, event TEXT, tool_id TEXT, call_id TEXT);"
                     " INSERT INTO audit VALUES (1.0, 'succeeded', 'm:f', '');")
    db.close()
    call_id = state.create(tmp_path, "m:f", {}, "code")
    assert state.owner(state.get(tmp_path, call_id)) is None
    assert [row["event"] for row in state.history(tmp_path)] == ["requested", "succeeded"]


def test_a_store_that_cannot_revoke_is_not_used_for_signed_tokens(library):
    (library / "old_store.py").write_text("class Store:\n    def __init__(self, root):\n        pass\n")
    (library / "toolscout.toml").write_text('[auth]\nmode = "signed"\n[storage]\nstate = "old_store:Store"\n')
    with pytest.raises(RuntimeError, match="revoke"):
        web.standalone(library)


def test_token_commands(library, capsys, monkeypatch):
    command = ["--root", str(library), "token"]
    assert cli.main([*command, "secret"]) == 0
    assert len(capsys.readouterr().out.strip()) >= auth.MIN_SECRET_LENGTH
    assert cli.main([*command, "create", "--user", "asha", "--role", "member", "--role", "x", "--expires", "1h"]) == 0
    output = capsys.readouterr()
    made = output.out.strip()
    assert auth.verify(library, made).caller.roles == ("member", "x")
    assert SECRET not in output.out + output.err
    assert cli.main([*command, "revoke", "--user", "asha"]) == 0
    assert auth.verify(library, made) is None
    capsys.readouterr()
    assert cli.main(["--root", str(library), "config"]) == 0
    shown = capsys.readouterr().out
    assert "TOOLSCOUT_SECRET is set" in shown and SECRET not in shown
    monkeypatch.delenv("TOOLSCOUT_SECRET")
    assert cli.main([*command, "create", "--user", "asha"]) == 1


def test_an_unknown_auth_mode_is_a_mistake(tmp_path):
    (tmp_path / "toolscout.toml").write_text('[auth]\nmode = "open"\n')
    with pytest.raises(ToolError):
        config.load(tmp_path)


def test_the_review_page_shows_who_may_call_and_warns(tmp_path):
    (tmp_path / "m.py").write_text(
        "from toolscout import Caller, tool\n\n@tool\ndef loans(member_id: int):\n    pass\n\n"
        '@tool(roles=["member"])\ndef own(member_id: int, caller: Caller):\n    pass\n')
    registry.sync(tmp_path)
    page = review.page(tmp_path, "t")
    assert page.count("does not ask who is calling") == 1
    assert "Only identified callers with one of these roles: member." in page
