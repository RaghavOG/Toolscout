"""ToolScout: mark Python functions as agent tools."""

from toolscout.sdk import Caller, Refused, ToolRequest, tool

__all__ = ["Caller", "Refused", "ToolRequest", "build", "mount", "register", "tool"]


def __getattr__(name):
    # Imported only when used, so marking a function stays cheap.
    if name == "mount":
        from toolscout.web import mount

        return mount
    if name == "build":
        from toolscout.server import build

        return build
    if name == "register":
        from toolscout.server import register

        return register
    raise AttributeError(name)
