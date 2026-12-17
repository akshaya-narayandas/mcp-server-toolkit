"""A small client that speaks to a server through a transport."""

from __future__ import annotations

from typing import Any

from .server import MCPServer
from .transport import InProcessTransport


class ClientError(Exception):
    """Raised when the server replies with a JSON-RPC error object."""

    def __init__(self, code: int, message: str, data: Any = None):
        self.code = code
        self.message = message
        self.data = data
        super().__init__(f"[{code}] {message}")


class Client:
    """Request/response client with auto-incrementing request ids.

    Accepts either an :class:`MCPServer` (wrapped in an in-process
    transport) or any transport object with a ``send(message)`` method.
    """

    def __init__(self, server_or_transport: MCPServer | InProcessTransport):
        if isinstance(server_or_transport, MCPServer):
            self.transport = InProcessTransport(server_or_transport)
        else:
            self.transport = server_or_transport
        self._next_id = 1
        self.server_info: dict[str, Any] = {}
        self.protocol_version: str | None = None

    def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        request_id = self._next_id
        self._next_id += 1
        message: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params is not None:
            message["params"] = params
        response = self.transport.send(message)
        if not isinstance(response, dict):
            raise ClientError(-32603, "Server returned no response to a request")
        if "error" in response:
            error = response["error"]
            raise ClientError(error["code"], error["message"], error.get("data"))
        return response.get("result")

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self.transport.send(message)

    # -- convenience wrappers ----------------------------------------------
    def initialize(
        self,
        client_name: str = "mcp-toolkit-demo-client",
        client_version: str = "0.1.0",
        protocol_version: str = "2025-03-26",
    ) -> dict[str, Any]:
        result = self.request(
            "initialize",
            {
                "protocolVersion": protocol_version,
                "capabilities": {},
                "clientInfo": {"name": client_name, "version": client_version},
            },
        )
        self.server_info = result.get("serverInfo", {})
        self.protocol_version = result.get("protocolVersion")
        self.notify("notifications/initialized")
        return result

    def ping(self) -> dict[str, Any]:
        return self.request("ping")

    def list_tools(self) -> list[dict[str, Any]]:
        return self.request("tools/list")["tools"]

    def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return self.request(
            "tools/call", {"name": name, "arguments": arguments or {}}
        )

    def list_resources(self) -> list[dict[str, Any]]:
        return self.request("resources/list")["resources"]

    def read_resource(self, uri: str) -> dict[str, Any]:
        return self.request("resources/read", {"uri": uri})

    def list_prompts(self) -> list[dict[str, Any]]:
        return self.request("prompts/list")["prompts"]

    def get_prompt(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return self.request(
            "prompts/get", {"name": name, "arguments": arguments or {}}
        )
