"""Your own checks around every request an agent makes.

[middleware] use = ["my_checks:office_hours"] names functions called as f(request, proceed), the
first listed outermost. Calling proceed() carries on, to the next function and then to ToolScout,
whose own checks (approval, roles, arguments, changed code) all happen inside it. Raise
toolscout.Refused to say no. Any other error also refuses.

These functions are your code running inside the server, so they are trusted like the rest of it.
"""

import inspect
import logging
from pathlib import Path

from toolscout import config
from toolscout.config import ToolError
from toolscout.sdk import Refused, ToolRequest

log = logging.getLogger(__name__)


def load(root: Path) -> list:
    """Import the functions when the server starts, so a mistake stops it there."""
    return check_all([config.plugin(root, spec) for spec in config.load(root)["middleware"]["use"]])


def check_all(functions: list) -> list:
    """Refuse anything that cannot be called as f(request, proceed)."""
    for function in functions:
        if not callable(function) or inspect.iscoroutinefunction(function):
            name = getattr(function, "__name__", repr(function))
            raise ToolError(f'middleware "{name}" must be an ordinary function (not async)')
    return functions


def run(functions: list, request: ToolRequest, action):
    """Call action() through every function."""

    def step(position: int):
        if position == len(functions):
            return action()
        used = []

        def proceed():
            if used:  # twice would run the tool, or queue the write, twice
                raise RuntimeError("proceed() was already called")
            used.append(True)
            return step(position + 1)

        return functions[position](request, proceed)

    try:
        return step(0)
    except Refused as error:
        raise ToolError(str(error) or "Refused.") from None
    except ToolError:
        raise
    except Exception:  # details go to the server's log, not to the agent
        log.exception("a %s request failed", request.action)
        raise ToolError("The server could not handle this request.") from None
