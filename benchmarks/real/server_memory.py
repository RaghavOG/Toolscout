"""Memory of a running `toolscout mcp` server on 1,000 tools, without and with numpy.

Usage: python server_memory.py <folder holding a numpy.py that raises ModuleNotFoundError>    (Windows)
"""

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import time

import services  # noqa: F401  (loads the keys)
from agent import NO_LIMITS, SCOUT, load_test
from build import PROJECTS
from measure import RESULTS

# "numpy, all threads" is what an app that mounts ToolScout would get if it had set nothing.
CASES = ("without numpy", "with numpy", "with numpy, all threads")


def python_process(pid: int) -> dict:
    """The venv's python.exe only starts the real one, so add the process and its children."""
    command = (f"ConvertTo-Json @(Get-CimInstance Win32_Process -Filter 'ProcessId={pid} or ParentProcessId={pid}' | "
               "ForEach-Object { Get-Process -Id $_.ProcessId } | Select-Object PrivateMemorySize64, WorkingSet64)")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True, check=True)
    found = json.loads(done.stdout)
    return {"reserved_mb": round(sum(p["PrivateMemorySize64"] for p in found) / 1e6, 1),
            "in_ram_mb": round(sum(p["WorkingSet64"] for p in found) / 1e6, 1)}


async def measure(case: str, hidden: str) -> dict:
    root = PROJECTS / "1000"
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    (root / "toolscout.toml").write_text(f'embeddings = "openai"\n[server]\nport = {port}\n' + NO_LIMITS)
    token = secrets.token_urlsafe(32)
    environment = {**os.environ, "TOOLSCOUT_TOKEN": token}
    if case == "without numpy":
        environment["PYTHONPATH"] = hidden
    if case.endswith("all threads"):
        environment["OPENBLAS_NUM_THREADS"] = str(os.cpu_count())
    server = subprocess.Popen([*SCOUT, str(root), "mcp", "--transport", "http"], env=environment,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.2)
        time.sleep(5)
        await load_test(f"http://127.0.0.1:{port}/mcp", token, "search_tools", lambda n: {"query": "open a file"}, 10, 1)
        return python_process(server.pid)
    finally:
        server.terminate()
        server.wait(timeout=20)
        (root / "toolscout.toml").write_text('embeddings = "openai"\n')


if __name__ == "__main__":
    data = {}
    for case in CASES:
        runs = [asyncio.run(measure(case, sys.argv[1])) for _ in range(3)]
        data[case] = {key: sorted(run[key] for run in runs)[1] for key in runs[0]}
        print(case, data[case], runs, flush=True)
    (RESULTS / "server_memory_numpy.json").write_text(json.dumps(data, indent=1))
