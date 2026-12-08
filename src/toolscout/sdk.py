"""The decorator and the caller type. The decorator only labels a function."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Caller:
    """Who is calling a tool.

    A parameter annotated with this is filled in by ToolScout from the signed token.
    The agent does not see the parameter and cannot set it.
    """

    user_id: str
    roles: tuple[str, ...] = ()

    def has_role(self, role: str) -> bool:
        return role in self.roles


def tool(function=None, *, writes: bool = False, roles: list[str] | None = None):
    def mark(target):
        target.__toolscout__ = {"writes": writes, "roles": list(roles or [])}
        return target

    return mark if function is None else mark(function)
