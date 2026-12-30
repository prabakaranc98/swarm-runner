"""Typed, traceable preconditions shared by host tools and installed plugins."""
import re


class ToolPrecondition(ValueError):
    def __init__(self, code: str, message: str):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", code):
            raise ValueError("Tool error codes must be stable lowercase identifiers")
        super().__init__(message)
        self.code = code


def tool_failure(name, error):
    result = {"ok": False, "tool": name, "error": str(error)}
    if isinstance(error, ToolPrecondition):
        result["error_code"] = error.code
    return result
