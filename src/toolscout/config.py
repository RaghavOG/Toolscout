"""Every setting lives in toolscout.toml. All of it is optional.

Treat that file like code: it can name Python functions to import, a server to send
text to and the environment variable that holds the key for it.
"""

import copy
import importlib
import sys
import tomllib
from pathlib import Path

FILE = "toolscout.toml"
OPENAI_URL = "https://api.openai.com/v1"
# "none": anyone who can connect. "shared": one token for everyone. "signed": a JWT per user.
# "module:function": your own login, see docs/guides/own-login.md.
AUTH_MODES = ("none", "shared", "signed")
EFFECTS = ["database-write", "database-read", "file-write", "delete", "process", "network-write",
           "network-read", "library-write", "library-call", "state-write", "dynamic"]

DEFAULTS = {
    "embeddings": {"provider": "none", "model": "", "base_url": OPENAI_URL, "api_key_env": "",
                   "timeout": 30, "batch_size": 100},
    "rerank": {"provider": "none", "model": "gpt-4o-mini", "base_url": OPENAI_URL, "api_key_env": "",
               "timeout": 15, "candidates": 20, "json_mode": True},
    "examples": {"provider": "none", "model": "gpt-4o-mini", "base_url": OPENAI_URL, "api_key_env": "",
                 "timeout": 30, "count": 5, "workers": 8},
    "search": {"provider": "builtin", "limit": 5, "max_limit": 20, "query_cache": 256},
    "approval": {"effects": ["database-write", "file-write", "delete", "process", "network-write",
                             "library-write", "state-write", "dynamic"], "trusted": [],
                 "dangerous": ["delete", "process", "dynamic"], "remote_dangerous": [],
                 "approver_must_differ": False},
    "run": {"python": "", "timeout": 30, "max_result_chars": 100_000, "approval_expiry": 3600,
            "env_file": "", "hide_env": []},
    "scan": {"exclude": []},
    "storage": {"directory": ".toolscout", "state": "sqlite"},
    "auth": {"mode": "shared", "secret_env": "TOOLSCOUT_SECRET"},
    "limits": {"calls_per_minute": 60, "calls_per_day": 2000, "concurrent_calls": 4, "max_request_kb": 64,
               "backend": "memory", "per_caller": ""},
    "middleware": {"use": []},
    "server": {"name": "toolscout", "instructions": "", "transport": "stdio", "host": "127.0.0.1",
               "port": 8000, "path": "/mcp", "token_env": "TOOLSCOUT_TOKEN", "allowed_origins": []},
}

TEMPLATE_HEADER = """# ToolScout settings. Every line is optional; the values shown are the defaults.
# Remove the "#" in front of a section name AND the settings you change.
# providers: "none", "openai" (any OpenAI-compatible URL), "local" (embeddings only),
# or your own function as "module:function".
"""


class ToolError(Exception):
    """A message that is safe to show to the agent."""


def load(root: Path) -> dict:
    """Defaults merged with the file. Unknown names are refused, so typos cannot pass silently."""
    settings = copy.deepcopy(DEFAULTS)
    path = root / FILE
    if not path.exists():
        return settings
    try:
        written = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as error:
        raise ToolError(f"{FILE}: {error}") from None
    for section, values in written.items():
        if section not in settings:
            raise ToolError(f"{FILE}: unknown section '{section}'")
        # Short form: embeddings = "openai"
        if isinstance(values, str) and "provider" in settings[section]:
            values = {"provider": values}
        if not isinstance(values, dict):
            raise ToolError(f"{FILE}: '{section}' must be a section")
        for key, value in values.items():
            if key not in settings[section]:
                raise ToolError(f"{FILE}: unknown setting '{section}.{key}'")
            _check(f"{section}.{key}", value, DEFAULTS[section][key])
            settings[section][key] = value
    unknown = (set(settings["approval"]["effects"]) | set(settings["approval"]["dangerous"])) - set(EFFECTS)
    if unknown:
        raise ToolError(f"{FILE}: unknown effects {sorted(unknown)}. Choose from {EFFECTS}")
    if settings["server"]["transport"] not in ("stdio", "http"):
        raise ToolError(f'{FILE}: server.transport must be "stdio" or "http"')
    if settings["auth"]["mode"] not in AUTH_MODES and ":" not in settings["auth"]["mode"]:
        raise ToolError(f'{FILE}: auth.mode must be one of {", ".join(AUTH_MODES)} or "module:function"')
    for section in ("embeddings", "rerank", "examples"):
        if not settings[section]["base_url"].startswith(("http://", "https://")):
            raise ToolError(f"{FILE}: {section}.base_url must start with http:// or https://")
    return settings


def _check(name: str, value, default) -> None:
    if type(value) is not type(default):
        raise ToolError(f"{FILE}: '{name}' must be of type {type(default).__name__}")
    if isinstance(value, list) and not all(isinstance(item, str) for item in value):
        raise ToolError(f"{FILE}: '{name}' must be a list of text values")
    # 0 switches that cache or that limit off.
    lowest = 0 if name == "search.query_cache" or name.startswith("limits.") else 1
    if type(value) is int and value < lowest:
        raise ToolError(f"{FILE}: '{name}' must be {lowest} or more")


def key_variable(section: dict) -> str:
    """Which environment variable holds the API key. Empty means send no key."""
    # The OpenAI key is never sent to a different address unless you name it yourself.
    return section["api_key_env"] or ("OPENAI_API_KEY" if section["base_url"].rstrip("/") == OPENAI_URL else "")


def read_env_file(path: Path) -> dict:
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, separator, value = line.partition("=")
        if separator and not name.lstrip().startswith("#"):
            values[name.strip().removeprefix("export ").strip()] = value.strip().strip("\"'")
    return values


def directory(root: Path) -> Path:
    """Where the search cache and the call database live."""
    folder = root / load(root)["storage"]["directory"]
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def plugin(root: Path, spec: str):
    """Import "module:function" from the project or from installed packages."""
    module, _, name = spec.partition(":")
    if not module or not name:
        raise ToolError(f'{FILE}: "{spec}" is not a known provider or a "module:function" name')
    if str(root) not in sys.path:
        sys.path.append(str(root))
    try:
        return getattr(importlib.import_module(module), name)
    except Exception as error:
        raise ToolError(f'{FILE}: cannot load "{spec}" ({type(error).__name__}: {error})') from None


def template() -> str:
    lines = [TEMPLATE_HEADER]
    for section, values in DEFAULTS.items():
        lines.append(f"# [{section}]")
        lines += [f"# {key} = {_toml(value)}" for key, value in values.items()]
        lines.append("")
    return "\n".join(lines)


def _toml(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        return "[" + ", ".join(_toml(item) for item in value) + "]"
    return str(value)
