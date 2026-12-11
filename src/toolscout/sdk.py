"""What your own code imports: the decorator, the caller and what middleware receives."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Caller:
    """Who is calling a tool.

    A parameter annotated with this is filled in by ToolScout with whoever your login says is calling.
    The agent does not see the parameter and cannot set it.
    """

    user_id: str
    roles: tuple[str, ...] = ()

    def has_role(self, role: str) -> bool:
        return role in self.roles


@dataclass(frozen=True)
class ToolRequest:
    """One request from an agent, as middleware sees it. Changing it changes nothing that runs."""

    action: str  # "search", "load", "call" or "status"
    caller: Caller | None = None
    tool_id: str = ""
    arguments: dict = field(default_factory=dict)
    query: str = ""
    call_id: str = ""


class Refused(Exception):
    """Raise this in middleware to say no. The message is shown to the agent."""


def tool(function=None, *, writes: bool = False, roles: list[str] | None = None, dangerous: bool = False,
         examples: list[str] | None = None):
    """Mark a function as a tool. Nothing is exposed until you sync and approve it.

    writes: it changes data, so each call waits for a person. Detected changes count anyway.
    roles: only callers with one of these roles may see or call it.
    dangerous: never offered over HTTP unless [approval] remote_dangerous names it; always waits for a person.
    examples: requests a user might type for it, which help search find it from vague wording.
    ToolScout reads these settings from the source code, so write them as plain values.
    """

    def mark(target):
        target.__toolscout__ = {"writes": writes, "roles": list(roles or []), "dangerous": dangerous,
                                "examples": list(examples or [])}
        return target

    return mark if function is None else mark(function)
