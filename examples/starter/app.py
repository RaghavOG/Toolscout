"""Your existing FastAPI app, with ToolScout added at /mcp.

The login and per-caller limits are named in toolscout.toml, so `toolscout check` and
`toolscout mcp --transport http` use the same ones.

Run: python -m uvicorn app:app --port 8000
"""

from fastapi import FastAPI

import toolscout

app = FastAPI()


@app.get("/health")
def health() -> dict:
    """One of your app's own routes. ToolScout does not touch it."""
    return {"ok": True}


toolscout.mount(app, root=".", path="/mcp")
