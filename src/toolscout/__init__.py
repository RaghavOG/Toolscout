"""ToolScout: mark Python functions as agent tools."""

from toolscout.sdk import tool

__all__ = ["mount", "register", "tool"]


def __getattr__(name):
    # Imported only when used, so marking a function stays cheap.
    if name == "mount":
        from toolscout.web import mount

        return mount
    if name == "register":
        from toolscout.server import register

        return register
    raise AttributeError(name)
