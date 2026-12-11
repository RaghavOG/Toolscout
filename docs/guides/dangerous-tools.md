# Dangerous tools

Some tools should never be one prompt away from a stranger: deleting things, running commands, `eval`.

A tool is **dangerous** when the scanner detects an effect listed in `[approval] dangerous` (by default `delete`,
`process` and `dynamic`), or when you mark it:

```python
@tool(dangerous=True)
def mail_every_member(subject: str, body: str) -> str:
    """Send an email to every member."""
```

Dangerous tools:

1. **Are not offered over HTTP** at all, unless you name them:
   ```toml
   [approval]
   remote_dangerous = ["mail:mail_every_member"]
   ```
2. Always wait for a person before running, even if marked trusted.
3. Are labelled in `toolscout list`, on the review page and in `toolscout check`.

Over stdio (your own computer) they are offered, and still wait for approval. Change what counts with
`[approval] dangerous = [...]`; `@tool(dangerous=True)` always counts.

## Why HTTP and not stdio

Over stdio the agent runs on your computer as you, with access to everything you have anyway. Over HTTP the agent
acts for someone else, and the request may carry text written by anyone: a document, an email, a web page. Keeping
irreversible actions off that path removes a whole class of prompt-injection outcomes, even if an approver clicks
through a request without reading it.

## Effects that count

| Effect | Detected from |
|---|---|
| `delete` | `os.remove`, `os.unlink`, `os.rmdir`, `shutil.rmtree`, `Path.unlink`, `Path.rmdir` |
| `process` | `subprocess.*`, `os.system`, `os.popen`, `os.exec*`, `os.spawn*` |
| `dynamic` | `eval`, `exec`, `__import__`, `importlib.import_module`, `getattr(...)(...)` |

Add any other effect to the list, for example `"network-write"` to keep tools that send emails or webhooks off HTTP.
See [reading code without running it](../concepts/static-analysis.md) for every effect.

Next: [approving calls](approving-calls.md).
