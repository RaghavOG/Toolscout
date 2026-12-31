"""Turn text into vectors. Off by default, so nothing leaves your machine unasked.

[embeddings] provider = "none" | "local" | "openai" | "module:function"
A custom function takes a list of texts and returns one list of numbers for each.
"""

import json
import os
import urllib.request
from pathlib import Path

from toolscout import config

LOCAL_MODEL = "BAAI/bge-small-en-v1.5"
OPENAI_MODEL = "text-embedding-3-small"
_local: dict = {}


class EmbeddingError(Exception):
    pass


def configured(root: Path):
    """Return (cache name, function) or None when vector search is off."""
    settings = config.load(root)["embeddings"]
    provider, model = settings["provider"], settings["model"]
    if provider == "none":
        return None
    if provider == "local":
        model = model or LOCAL_MODEL
        return model, lambda texts: _embed_local(texts, model)
    if provider == "openai":
        model = model or OPENAI_MODEL
        url = settings["base_url"].rstrip("/")
        # A different server gives different vectors, so it gets its own cache.
        name = model if url == config.OPENAI_URL else f"{model} @ {url}"
        return name, lambda texts: _embed_openai(root, texts)
    custom = config.plugin(root, provider)

    def embed(texts: list[str]):
        try:
            return custom(texts)
        except Exception as error:
            raise EmbeddingError(f"{provider} failed: {type(error).__name__}: {error}") from None

    return f"{provider} {model}".strip(), embed


def _embed_local(texts: list[str], model: str) -> list[list[float]]:
    try:
        from fastembed import TextEmbedding
    except ImportError:
        raise EmbeddingError('local embeddings need: pip install "toolscout[local]"') from None
    if model not in _local:
        # The first use downloads the model.
        _local[model] = TextEmbedding(model)
    return [vector.tolist() for vector in _local[model].embed(texts)]


def _api_key(root: Path, variable: str = "OPENAI_API_KEY") -> str:
    if os.environ.get(variable):
        return os.environ[variable]
    for path in (root / ".env", Path.cwd() / ".env"):
        if path.is_file() and (value := config.read_env_file(path).get(variable)):
            return value
    raise EmbeddingError(f"{variable} is not set (environment or .env)")


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """urllib would send the API key on to wherever a redirect points."""

    def redirect_request(self, *args):
        return None


_http = urllib.request.build_opener(_NoRedirects)


def post(root: Path, settings: dict, route: str, body: dict) -> dict:
    """Call an OpenAI-compatible server."""
    headers = {"Content-Type": "application/json"}
    if variable := config.key_variable(settings):
        headers["Authorization"] = f"Bearer {_api_key(root, variable)}"
    request = urllib.request.Request(
        settings["base_url"].rstrip("/") + route, data=json.dumps(body).encode(), headers=headers)
    with _http.open(request, timeout=settings["timeout"]) as response:
        return json.load(response)


def _embed_openai(root: Path, texts: list[str]) -> list[list[float]]:
    settings = config.load(root)["embeddings"]
    size = settings["batch_size"]
    vectors: list = []
    for start in range(0, len(texts), size):
        body = {"model": settings["model"] or OPENAI_MODEL, "input": texts[start:start + size]}
        try:
            data = post(root, settings, "/embeddings", body)["data"]
            vectors += [item["embedding"] for item in sorted(data, key=lambda item: item["index"])]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise EmbeddingError(f"embedding request failed: {error}") from None
    return vectors
