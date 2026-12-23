"""A local page to see what each tool can touch, then approve or block it, and to decide on waiting calls.

Listens on 127.0.0.1 only, needs the secret in the link, and uses no JavaScript.
"""

import hashlib
import hmac
import html
import json
import logging
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from toolscout import config, examples, index, registry, runner, state
from toolscout.effects import CHANGES, Project

log = logging.getLogger(__name__)

# Parameter names that usually point at one person's records.
PERSON_IDS = {"user_id", "member_id", "customer_id", "account_id", "owner_id", "patient_id", "employee_id"}

STYLE = """
:root{--bg:#fff;--fg:#1c1c1c;--muted:#666;--line:#ddd;--bad:#a61b1b;--ok:#1d6b35;--warn:#8a5300}
@media(prefers-color-scheme:dark){:root{--bg:#161616;--fg:#eee;--muted:#aaa;--line:#383838;--bad:#ff8a80;
--ok:#7fd69a;--warn:#ffc266}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;max-width:860px;margin:auto;padding:16px}
article{border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:14px 0;overflow-wrap:anywhere}
h2{font-size:16px;margin:0}code{font-family:ui-monospace,monospace;font-size:13px}
.badge{border:1px solid currentColor;border-radius:99px;padding:0 8px;font-size:12px;margin-right:4px}
.approved{color:var(--ok)}.blocked,.change{color:var(--bad)}.pending{color:var(--warn)}.muted,.read{color:var(--muted)}
ul{list-style:none;margin:4px 0;padding-left:18px;border-left:1px solid var(--line)}
input{font:inherit;margin-right:6px}
button{font:inherit;padding:4px 14px;margin-right:6px;border:1px solid var(--line);border-radius:6px;
background:transparent;color:var(--fg);cursor:pointer}pre{white-space:pre-wrap;color:var(--muted)}
"""


def fingerprint(entry: dict) -> str:
    """Changes whenever anything shown for approval changes."""
    shown = {key: value for key, value in entry.items() if key != "status"}
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()


def decide(root: Path, tool_id: str, action: str, seen: str) -> str:
    """Apply a button press, but only to the version that was on screen."""
    registry.sync(root)
    entry = registry.load(root).get(tool_id)
    if action not in ("approved", "blocked") or entry is None:
        return "That tool no longer exists."
    # Blocking is always safe; approving needs the code to be unchanged.
    if action == "approved" and fingerprint(entry) != seen:
        return f"{tool_id} changed since the page was loaded. Review it again."
    registry.set_status(root, tool_id, action)
    if action == "approved":
        try:
            index.prepare(root)
        except Exception as error:  # the approval stands either way
            log.warning("search not prepared, the first search will try again: %s", error)
    return f"{tool_id} {action}."


def decide_call(root: Path, call_id: str, action: str, by: str) -> str:
    """Run or refuse one waiting call. The same checks apply as for `toolscout approve`."""
    if action == "deny":
        runner.deny(root, call_id, by)
        return f"Call {call_id} denied."
    result = json.dumps(runner.approve(root, call_id, by), ensure_ascii=False)
    return f"Call {call_id} ran. Result: {result[:500]}{'...' if len(result) > 500 else ''}"


def _waiting(root: Path, token: str) -> str:
    """The calls that wait for a person, with everything the agent asked for."""
    escape, cards = html.escape, []
    for call in state.pending(root):
        asked_by = state.owner(call)
        who = f"Asked by {asked_by['user_id']}." if asked_by else "Asked over a connection that identifies nobody."
        arguments = json.dumps(json.loads(call["arguments"]), indent=2, ensure_ascii=False)
        cards.append(f"""<article><h2><code>{escape(call['tool_id'])}</code> <span class="badge pending">waiting</span></h2>
<div class="muted">{escape(who)}</div><pre>{escape(arguments)}</pre>
<form method="post" action="/?token={escape(token)}">
<input type="hidden" name="token" value="{escape(token)}"><input type="hidden" name="call" value="{escape(call['id'])}">
<label>Your name <input name="by" autocomplete="name"></label>
<button name="action" value="run">Approve and run</button><button name="action" value="deny">Deny</button>
</form></article>""")
    return f"<h1>Waiting calls</h1>{''.join(cards)}" if cards else ""


def page(root: Path, token: str, message: str = "") -> str:
    report = registry.sync(root)
    project, cards = Project(root), []
    known = examples.known(root, registry.load(root))
    escape = html.escape
    for tool_id, entry in sorted(registry.load(root).items(), key=lambda item: (item[1]["status"] != "pending", item[0])):
        kinds = "".join(_badge(kind) for kind in entry.get("effects", [])) or '<span class="muted">no effects detected</span>'
        gate = "each call waits for approval" if entry["writes"] else "calls run without asking"
        parameters = ", ".join(entry["parameters"]["properties"]) or "none"
        notes = _warnings(entry)
        if startup := project.startup(entry["file"]):
            notes.append(f"Code outside functions runs before every call: {'; '.join(startup)}.")
        if registry.dangerous(root, entry):
            where = ("It is offered over HTTP because [approval] remote_dangerous names it."
                     if tool_id in config.load(root)["approval"]["remote_dangerous"]
                     else "It is offered to local connections only.")
            notes.insert(0, f"Dangerous: every call waits for a person. {where}")
        warning = "".join(f'<div class="pending">{escape(text)}</div>' for text in notes)
        said = known.get(tool_id, [])
        asked = f'<div class="muted">Found for requests like: {escape("; ".join(said))}</div>' if said else ""
        cards.append(f"""<article>
<h2><code>{escape(tool_id)}</code> <span class="badge {escape(entry['status'])}">{escape(entry['status'])}</span></h2>
<pre>{escape(entry['description'] or 'No description.')}</pre>
<div>{kinds}</div><div class="muted">Parameters: {escape(parameters)}. If approved, {gate}.</div>
<div class="muted">{escape(_who_may_call(entry))}</div>{warning}{asked}
<details><summary>Call tree</summary>{_tree(project.tree(entry['file'], entry['function']))}</details>
<form method="post" action="/?token={escape(token)}">
<input type="hidden" name="token" value="{escape(token)}"><input type="hidden" name="id" value="{escape(tool_id)}">
<input type="hidden" name="seen" value="{fingerprint(entry)}">
<button name="action" value="approved">Approve</button><button name="action" value="blocked">Block</button>
</form></article>""")
    problems = "".join(f'<p class="blocked">{escape(p)}</p>' for p in report["problems"])
    note = f'<p role="status"><strong>{escape(message)}</strong></p>' if message else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ToolScout review</title><style>{STYLE}</style></head>
<body>{note}{_waiting(root, token)}<h1>Tool review</h1>
<p class="muted">Effects are what the scanner detected. An empty list is not proof of safety.</p>
{problems}{''.join(cards) or '<p>No functions are marked with @tool yet.</p>'}</body></html>"""


def _who_may_call(entry: dict) -> str:
    if entry.get("roles"):
        text = f"Only identified callers with one of these roles: {', '.join(entry['roles'])}."
    elif entry.get("caller"):
        text = "Only identified callers."
    else:
        text = "Anyone who can connect may call it."
    return text + (f" The server fills in '{entry['caller']}'." if entry.get("caller") else "")


def _warnings(entry: dict) -> list[str]:
    named = sorted(PERSON_IDS & set(entry["parameters"]["properties"]))
    if named and not entry.get("caller"):
        return [f"Takes {', '.join(named)} but does not ask who is calling, so a caller can pass anyone's."]
    return []


def _badge(kind: str) -> str:
    return f'<span class="badge {"change" if kind in CHANGES else "read"}">{html.escape(kind)}</span>'


def _tree(node: dict) -> str:
    effects = "".join(f"<li>{_badge(kind)}<code>{html.escape(what)}</code> line {line}</li>"
                      for kind, what, line in node["effects"])
    children = "".join(f"<li>{_tree(child)}</li>" for child in node["calls"])
    inner = f"<ul>{effects}{children}</ul>" if effects or children else ""
    return f"<code>{html.escape(node['name'])}</code>{inner}"


def server(root: Path, port: int = 0, token: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    token = token or secrets.token_urlsafe(24)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # the link holds the secret, so do not log requests
            pass

        def _allowed(self, given: str) -> bool:
            # The Host check stops another website's address from being pointed here.
            port_now = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port_now}", f"localhost:{port_now}"}
            return self.headers.get("Host") in hosts and hmac.compare_digest(given.encode(), token.encode())

        def _send(self, status: int, body: str):
            data = body.encode()
            self.send_response(status)
            for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))),
                                ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                                                            "form-action 'self'; frame-ancestors 'none'"),
                                ("Referrer-Policy", "same-origin"), ("Cache-Control", "no-store"),
                                ("X-Content-Type-Options", "nosniff")):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def _render(self, message: str = ""):
            try:
                with lock:
                    body = page(root, token, message)
            except registry.ToolError as error:
                return self._send(500, html.escape(str(error)))
            self._send(200, body)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path != "/" or not self._allowed(parse_qs(url.query).get("token", [""])[0]):
                return self._send(403, "Forbidden. Use the link printed in the terminal.")
            self._render()

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= 10_000:
                return self._send(400, "Bad request")
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode("utf-8", "replace")).items()}
            if not self._allowed(form.get("token", "")):
                return self._send(403, "Forbidden")
            try:
                with lock:
                    if form.get("action") in ("run", "deny"):
                        message = decide_call(root, form.get("call", ""), form["action"], form.get("by", ""))
                    else:
                        message = decide(root, form.get("id", ""), form.get("action", ""), form.get("seen", ""))
            except registry.ToolError as error:
                message = str(error)
            self._render(message)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler), token


def run(root: Path, port: int = 0, open_browser: bool = True) -> None:
    httpd, token = server(root, port)
    link = f"http://127.0.0.1:{httpd.server_address[1]}/?token={token}"
    print(f"Review tools at:\n  {link}\nPress Ctrl+C to stop.", flush=True)
    if open_browser:
        webbrowser.open(link)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
