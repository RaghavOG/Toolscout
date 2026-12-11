# Getting started

Four short pages take you from nothing to an agent calling your own functions.

<div class="grid cards" markdown>

-   :material-download: **[Installation](installation.md)**

    ---

    Install ToolScout into your project's virtual environment, with optional extras.

-   :material-rocket-launch-outline: **[Quickstart](quickstart.md)**

    ---

    Mark three functions, approve them, search them and call one. Five minutes, no API key.

-   :material-language-python: **[Add it to a FastAPI app](fastapi-app.md)**

    ---

    A real app with a database, its own login, members and support staff.

-   :material-robot-outline: **[Connect an agent](connect-an-agent.md)**

    ---

    Claude Code, Claude Desktop, Cursor, any MCP client, or your own Python code.

</div>

## What you need

- Python **3.12** or newer.
- Functions you want agents to use, with type hints and a docstring.
- Optional: an OpenAI API key (or any OpenAI-compatible server, or a local model) for vector search.

## The three words to know

Tool
:   A Python function marked with `@tool`. Nothing is offered to agents until a person approves it.

Approve (a tool)
:   `toolscout allow` or the review page: "agents may use this function".

Approve (a call)
:   `toolscout approve <call_id>`: "run this one write, with these arguments, now". Tools that change data need this
    every time.
