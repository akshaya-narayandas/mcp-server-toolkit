"""JSON-RPC 2.0 error codes and the exception type used across the toolkit.

The codes below are the standard ones defined by the JSON-RPC 2.0
specification, plus two implementation-defined server errors in the
reserved ``-32000`` to ``-32099`` range.
"""

from __future__ import annotations

from typing import Any

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

# Implementation-defined server errors (reserved range -32000..-32099).
SERVER_ERROR = -32000
RESOURCE_NOT_FOUND = -32002

_DEFAULT_MESSAGES = {
    PARSE_ERROR: "Parse error",
    INVALID_REQUEST: "Invalid Request",
    METHOD_NOT_FOUND: "Method not found",
    INVALID_PARAMS: "Invalid params",
    INTERNAL_ERROR: "Internal error",
    SERVER_ERROR: "Server error",
    RESOURCE_NOT_FOUND: "Resource not found",
}


class JsonRpcError(Exception):
    """An error that maps directly onto a JSON-RPC error object."""

    def __init__(self, code: int, message: str | None = None, data: Any = None):
        self.code = code
        self.message = message or _DEFAULT_MESSAGES.get(code, "Unknown error")
        self.data = data
        super().__init__(f"[{code}] {self.message}")

    def to_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            error["data"] = self.data
        return error


class ToolError(Exception):
    """Raised by a tool handler to report a tool-level failure.

    Unlike :class:`JsonRpcError`, a ``ToolError`` is returned to the caller
    as a normal ``tools/call`` result with ``isError: true`` so the client
    (or model) can see the message and react, rather than as a protocol
    error.
    """


class SchemaValidationError(Exception):
    """Raised when a value does not satisfy a JSON-schema-style schema."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))
