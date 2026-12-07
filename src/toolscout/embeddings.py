"""Turn text into vectors. Off by default, so nothing leaves your machine unasked.

Choose in toolscout.toml:   embeddings = "none" | "local" | "openai"
"""

import json
import os
import tomllib
import urllib.request
from pathlib import Path

LOCAL_MODEL = "BAAI/bge-small-en-v1.5"
OPENAI_MODEL = "text-embedding-3-small"
_local = {}


class EmbeddingError(Exception):
    pass


def configured(root: Path):
    """Return (model name, function) or None when vector search is off."""
    path = root / "toolscout.toml"
    choice = "none"
    if path.exists():
        choice = tomllib.loads(path.read_text(encoding="utf-8")).get("embeddings", "none")
    if choice == "none":
        return None
    if choice == "local":
        return LOCAL_MODEL, _embed_local
    if choice == "openai":
        return OPENAI_MODEL, lambda texts: _embed_openai(root, texts)
    raise EmbeddingError(f'embeddings must be "none", "local" or "openai", not "{choice}"')


def _embed_local(texts: list[str]) -> list[list[float]]:
    try:
        from fastembed import TextEmbedding
    except ImportError:
        raise EmbeddingError('local embeddings need: pip install "toolscout[local]"') from None
    if "model" not in _local:
        # The first use downloads the model.
        _local["model"] = TextEmbedding(LOCAL_MODEL)
    return [vector.tolist() for vector in _local["model"].embed(texts)]


def _api_key(root: Path) -> str:
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    for path in (root / ".env", Path.cwd() / ".env"):
        if path.is_file():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                name, _, value = line.partition("=")
                if name.strip() == "OPENAI_API_KEY" and value.strip():
                    return value.strip().strip("\"'")
    raise EmbeddingError("OPENAI_API_KEY is not set (environment or .env)")


def _embed_openai(root: Path, texts: list[str]) -> list[list[float]]:
    key = _api_key(root)
    vectors: list = []
    for start in range(0, len(texts), 100):
        request = urllib.request.Request(
            "https://api.openai.com/v1/embeddings",
            data=json.dumps({"model": OPENAI_MODEL, "input": texts[start:start + 100]}).encode(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.load(response)["data"]
        except OSError as error:
            raise EmbeddingError(f"OpenAI request failed: {error}") from None
        vectors += [item["embedding"] for item in sorted(data, key=lambda item: item["index"])]
    return vectors
