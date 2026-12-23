# FAQ

**Is this an MCP server, a library or a framework?**
A library that gives you an MCP server. You import `@tool` in your code and serve with `toolscout mcp`, `mount()`
in your app, or `register()` on your own FastMCP server.

**Does it work with Claude, GPT, Gemini, local models?**
With any MCP client, whatever model it uses. The model choice is the client's. ToolScout's own optional model calls
(embeddings, example requests, reranking) work with OpenAI, any OpenAI-compatible server, or your own functions.

**Does it send my code anywhere?**
No. Without `[embeddings]`, `[examples]` or `[rerank]` nothing leaves your machine. With them, approved tools' ids,
descriptions and parameter names are sent to the model you chose; never function bodies.

**Why not just give the model all my tools?**
Below about 20–30 tools, do that. Above, every request carries every definition, accuracy falls, and past 128 tools
the OpenAI API refuses. See [why](../concepts/why.md).

**Can it use tools from other MCP servers, or written in other languages?**
No. It searches Python functions in your project.

**Is it a sandbox?**
No. Each call runs in its own process for isolation and a time limit, with the server user's full access. See the
[security model](../concepts/security-model.md).

**Can a model approve its own writes?**
No. There is no approve tool over MCP; approval is a command a person runs.

**How do I approve from Slack or a web page?**
There is a local page (`toolscout review`) and the command line. For Slack or your own admin page, call
`toolscout.runner.approve(root, call_id, by)` from your code.

**Does it scale to several servers?**
Yes, with a shared [call store and limit counter](../guides/custom-backends.md). The HTTP route is stateless when
callers are identified. Only SQLite and in-memory counting are included.

**Is it on PyPI?**
Not yet. The package is built and tested on every push; the first release is waiting for its author. Until then see
[installation](../getting-started/installation.md).
