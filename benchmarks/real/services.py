"""Small REST clients for OpenAI, Qdrant and Pinecone, with optional connection reuse.

Keys come from toolscout/.env and are never printed. Everything created is named
toolscout-bench, so nothing else in your accounts is touched.
"""

import http.client
import json
import os
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from toolscout import config

ROOT = Path(__file__).resolve().parents[2]
ENV = config.read_env_file(ROOT / ".env")
# For this process only: the generated projects have no .env of their own.
os.environ.setdefault("OPENAI_API_KEY", ENV["OPENAI_API_KEY"])
NAME = "toolscout-bench"
PINECONE_API = "https://api.pinecone.io"
_local = threading.local()


def send(method: str, url: str, headers: dict, body=None, reuse: bool = False, timeout: float = 60):
    """One HTTP request. reuse=True keeps the connection open between calls."""
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "toolscout-bench", **headers}
    if not reuse:
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"null")
    parts = urlsplit(url)
    pool = _local.__dict__.setdefault("pool", {})
    for attempt in (1, 2):
        connection = pool.get(parts.netloc) or http.client.HTTPSConnection(parts.netloc, timeout=timeout)
        pool[parts.netloc] = connection
        try:
            connection.request(method, parts.path + (f"?{parts.query}" if parts.query else ""), data, headers)
            response = connection.getresponse()
            answer = response.read()
            break
        except (http.client.HTTPException, OSError):
            connection.close()
            pool.pop(parts.netloc, None)
            if attempt == 2:
                raise
    if response.status >= 300:
        raise RuntimeError(f"HTTP {response.status} from {parts.netloc}: {answer[:200]!r}")
    return json.loads(answer or b"null")


def openai(route: str, body: dict, reuse: bool = False):
    return send("POST", f"https://api.openai.com/v1{route}",
                {"Authorization": f"Bearer {ENV['OPENAI_API_KEY']}"}, body, reuse)


def embed(texts: list[str], reuse: bool = False) -> list[list[float]]:
    vectors = []
    for start in range(0, len(texts), 100):
        data = openai("/embeddings", {"model": "text-embedding-3-small", "input": texts[start:start + 100]}, reuse)["data"]
        vectors += [item["embedding"] for item in sorted(data, key=lambda item: item["index"])]
    return vectors


def qdrant(method: str, path: str, body=None, reuse: bool = False):
    base = ENV["QDRANT_CLUSTER_URL"].rstrip("/")
    return send(method, base + path, {"api-key": ENV["QDRANT_API_KEY"]}, body, reuse)


def pinecone(method: str, url: str, body=None, reuse: bool = False):
    return send(method, url, {"Api-Key": ENV["PINECONE_API_KEY"], "X-Pinecone-API-Version": "2025-01"}, body, reuse)
