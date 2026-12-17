"""The JSON-RPC 2.0 server core.

``MCPServer`` is transport-agnostic: feed it a raw JSON string with
:meth:`MCPServer.handle_raw` or an already-parsed message with
:meth:`MCPServer.handle_message`, and it returns the response (or
``None`` for notifications, which by definition get no reply).

Methods implemented, modelled on the Model Context Protocol:

- ``initialize`` / ``notifications/initialized`` — capability handshake
- ``ping``
- ``tools/list``, ``tools/call``
- ``resources/list``, ``resources/read``
- ``prompts/list``, ``prompts/get``
- ``notifications/cancelled`` — accepted and ignored

Batch requests (a JSON array of request objects) are also supported,
as in plain JSON-RPC 2.0.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from .errors import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    RESOURCE_NOT_FOUND,
    SERVER_ERROR,
    JsonRpcError,
    SchemaValidationError,
    ToolError,
)
from .registry import Registry
from .validation import validate

# Protocol revisions this educational implementation recognises during the
# handshake. If the client asks for one of these it is echoed back;
# otherwise the server answers with its newest supported revision.
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26")

# Methods that may be called before ``initialize`` when the server is
# created with ``require_initialize=True``.
_PRE_INIT_METHODS = {"initialize", "ping"}


class MCPServer:
    """A from-scratch, MCP-style tool server speaking JSON-RPC 2.0."""

    def __init__(
        self,
        name: str = "mcp-server-toolkit",
        version: str = "0.1.0",
        registry: Registry | None = None,
        instructions: str = "",
        require_initialize: bool = False,
    ):
        self.name = name
        self.version = version
        self.registry = registry or Registry()
        self.instructions = instructions
        self.require_initialize = require_initialize
        self.initialized = False
        self.client_info: dict[str, Any] = {}
        self._methods: dict[str, Callable[[dict[str, Any]], Any]] = {
            "initialize": self._initialize,
            "ping": lambda params: {},
            "tools/list": self._tools_list,
            "tools/call": self._tools_call,
            "resources/list": self._resources_list,
            "resources/read": self._resources_read,
            "prompts/list": self._prompts_list,
            "prompts/get": self._prompts_get,
            "notifications/initialized": lambda params: {},
            "notifications/cancelled": lambda params: {},
        }

    # -- registration helpers ---------------------------------------------
    def register_tool(self, name, description, input_schema, handler):
        return self.registry.register_tool(name, description, input_schema, handler)

    def tool(self, name: str, description: str, input_schema: dict[str, Any]):
        """Decorator form of :meth:`register_tool`."""

        def decorator(func):
            self.registry.register_tool(name, description, input_schema, func)
            return func

        return decorator

    def register_resource(self, uri, name, description, reader, mime_type="text/plain"):
        return self.registry.register_resource(uri, name, description, reader, mime_type)

    def register_prompt(self, name, description, arguments, handler):
        return self.registry.register_prompt(name, description, arguments, handler)

    @property
    def methods(self) -> list[str]:
        return sorted(self._methods)

    # -- entry points ------------------------------------------------------
    def handle_raw(self, raw: str | bytes) -> str | None:
        """Handle one raw JSON payload; return the raw JSON response or None."""
        if isinstance(raw, bytes):
            try:
                raw = raw.decode("utf-8")
            except UnicodeDecodeError:
                return json.dumps(self._error_response(None, JsonRpcError(PARSE_ERROR)))
        try:
            message = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return json.dumps(self._error_response(None, JsonRpcError(PARSE_ERROR)))
        response = self.handle_message(message)
        return None if response is None else json.dumps(response)

    def handle_message(self, message: Any) -> Any:
        """Handle a parsed message (single request or batch)."""
        if isinstance(message, list):
            if not message:
                return self._error_response(None, JsonRpcError(INVALID_REQUEST))
            responses = []
            for item in message:
                response = self._handle_single(item)
                if response is not None:
                    responses.append(response)
            return responses or None
        return self._handle_single(message)

    # -- dispatch ----------------------------------------------------------
    def _handle_single(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return self._error_response(None, JsonRpcError(INVALID_REQUEST))

        request_id = message.get("id")
        has_id = "id" in message
        method = message.get("method")
        params = message.get("params", {})

        structurally_valid = (
            message.get("jsonrpc") == "2.0"
            and isinstance(method, str)
            and bool(method)
            and (not has_id or request_id is None or isinstance(request_id, (str, int)))
            and not isinstance(request_id, bool)
            and isinstance(params, dict)
        )
        if not structurally_valid:
            # Even without a usable id we reply (with id null): the sender
            # cannot be assumed to have meant a notification.
            safe_id = request_id if isinstance(request_id, (str, int)) and not isinstance(
                request_id, bool
            ) else None
            return self._error_response(safe_id, JsonRpcError(INVALID_REQUEST))

        is_notification = not has_id
        try:
            if (
                self.require_initialize
                and not self.initialized
                and method not in _PRE_INIT_METHODS
                and not method.startswith("notifications/")
            ):
                raise JsonRpcError(
                    SERVER_ERROR, "Server not initialized: call initialize first"
                )
            handler = self._methods.get(method)
            if handler is None:
                raise JsonRpcError(METHOD_NOT_FOUND, f"Method not found: {method}")
            result = handler(params)
        except JsonRpcError as exc:
            if is_notification:
                return None
            return self._error_response(request_id, exc)
        except Exception:  # handler bug: never leak a traceback to the wire
            if is_notification:
                return None
            return self._error_response(request_id, JsonRpcError(INTERNAL_ERROR))

        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error_response(request_id: Any, error: JsonRpcError) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": error.to_dict()}

    # -- method implementations --------------------------------------------
    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        requested = params.get("protocolVersion")
        if requested is not None and not isinstance(requested, str):
            raise JsonRpcError(INVALID_PARAMS, "protocolVersion must be a string")
        negotiated = (
            requested
            if requested in SUPPORTED_PROTOCOL_VERSIONS
            else SUPPORTED_PROTOCOL_VERSIONS[-1]
        )
        client_info = params.get("clientInfo", {})
        self.client_info = client_info if isinstance(client_info, dict) else {}
        self.initialized = True
        result: dict[str, Any] = {
            "protocolVersion": negotiated,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {"name": self.name, "version": self.version},
        }
        if self.instructions:
            result["instructions"] = self.instructions
        return result

    def _tools_list(self, params: dict[str, Any]) -> dict[str, Any]:
        return {"tools": [tool.describe() for tool in self.registry.tools.values()]}

    def _tools_call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise JsonRpcError(INVALID_PARAMS, "tools/call requires a tool 'name'")
        tool = self.registry.tools.get(name)
        if tool is None:
            raise JsonRpcError(INVALID_PARAMS, f"Unknown tool: {name}")
        arguments = params.get("arguments", {})
        if not isinstance(arguments, dict):
            raise JsonRpcError(INVALID_PARAMS, "tool 'arguments' must be an object")
        errors = validate(arguments, tool.input_schema)
        if errors:
            raise JsonRpcError(
                INVALID_PARAMS,
                f"Invalid arguments for tool {name!r}",
                data={"errors": errors},
            )
        try:
            outcome = tool.handler(arguments)
        except ToolError as exc:
            return {
                "content": [{"type": "text", "text": str(exc)}],
                "isError": True,
            }
        except SchemaValidationError as exc:
            raise JsonRpcError(
                INVALID_PARAMS, str(exc), data={"errors": exc.errors}
            ) from exc
        return self._normalise_tool_result(outcome)

    @staticmethod
    def _normalise_tool_result(outcome: Any) -> dict[str, Any]:
        if isinstance(outcome, dict) and "content" in outcome:
            result = dict(outcome)
            result.setdefault("isError", False)
            return result
        if isinstance(outcome, str):
            text = outcome
        else:
            try:
                text = json.dumps(outcome, sort_keys=True)
            except (TypeError, ValueError) as exc:
                raise JsonRpcError(
                    INTERNAL_ERROR, "Tool returned a non-JSON-serialisable result"
                ) from exc
        return {"content": [{"type": "text", "text": text}], "isError": False}

    def _resources_list(self, params: dict[str, Any]) -> dict[str, Any]:
        return {
            "resources": [
                resource.describe() for resource in self.registry.resources.values()
            ]
        }

    def _resources_read(self, params: dict[str, Any]) -> dict[str, Any]:
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri:
            raise JsonRpcError(INVALID_PARAMS, "resources/read requires a 'uri'")
        resource = self.registry.resources.get(uri)
        if resource is None:
            raise JsonRpcError(
                RESOURCE_NOT_FOUND, f"Resource not found: {uri}", data={"uri": uri}
            )
        return {
            "contents": [
                {"uri": uri, "mimeType": resource.mime_type, "text": resource.reader()}
            ]
        }

    def _prompts_list(self, params: dict[str, Any]) -> dict[str, Any]:
        return {
            "prompts": [prompt.describe() for prompt in self.registry.prompts.values()]
        }

    def _prompts_get(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise JsonRpcError(INVALID_PARAMS, "prompts/get requires a prompt 'name'")
        prompt = self.registry.prompts.get(name)
        if prompt is None:
            raise JsonRpcError(INVALID_PARAMS, f"Unknown prompt: {name}")
        arguments = params.get("arguments", {})
        if not isinstance(arguments, dict):
            raise JsonRpcError(INVALID_PARAMS, "prompt 'arguments' must be an object")
        missing = [
            arg["name"]
            for arg in prompt.arguments
            if arg.get("required") and arg["name"] not in arguments
        ]
        if missing:
            raise JsonRpcError(
                INVALID_PARAMS,
                f"Missing required prompt argument(s): {', '.join(missing)}",
                data={"missing": missing},
            )
        outcome = prompt.handler(arguments)
        if isinstance(outcome, dict) and "messages" in outcome:
            messages = outcome["messages"]
        elif isinstance(outcome, list):
            messages = outcome
        else:
            messages = [
                {"role": "user", "content": {"type": "text", "text": str(outcome)}}
            ]
        return {"description": prompt.description, "messages": messages}
