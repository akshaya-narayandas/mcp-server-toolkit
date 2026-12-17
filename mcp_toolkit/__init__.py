"""mcp-server-toolkit: an educational, from-scratch MCP-style tool server.

This package is an independent reimplementation inspired by the concepts
of the Model Context Protocol (tools, resources, prompts over JSON-RPC
2.0). It is **not** the official MCP SDK and does not talk to any
external service.
"""

from .client import Client, ClientError
from .errors import JsonRpcError, SchemaValidationError, ToolError
from .registry import Prompt, Registry, Resource, Tool
from .sample import build_sample_server
from .server import MCPServer
from .transport import InProcessTransport, StdioTransport, run_stdio
from .validation import validate, validate_or_raise

__version__ = "0.1.0"

__all__ = [
    "Client",
    "ClientError",
    "InProcessTransport",
    "JsonRpcError",
    "MCPServer",
    "Prompt",
    "Registry",
    "Resource",
    "SchemaValidationError",
    "StdioTransport",
    "Tool",
    "ToolError",
    "build_sample_server",
    "run_stdio",
    "validate",
    "validate_or_raise",
    "__version__",
]
