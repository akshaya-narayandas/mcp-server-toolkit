"""Transports: how JSON-RPC messages travel between client and server.

Two transports are provided:

- :class:`InProcessTransport` — direct method calls in the same process,
  handy for tests, demos and embedding.
- :class:`StdioTransport` — newline-delimited JSON over stdin/stdout,
  the same framing MCP uses for local servers. One JSON message per
  line; blank lines are ignored; notifications produce no output line.
"""

from __future__ import annotations

import sys
from typing import Any, TextIO

from .server import MCPServer


class InProcessTransport:
    """Delivers parsed messages straight to a server instance."""

    def __init__(self, server: MCPServer):
        self.server = server

    def send(self, message: dict[str, Any] | list[Any]) -> Any:
        return self.server.handle_message(message)

    def send_raw(self, raw: str) -> str | None:
        return self.server.handle_raw(raw)


class StdioTransport:
    """Serves a server over newline-delimited JSON streams."""

    def __init__(
        self,
        server: MCPServer,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
    ):
        self.server = server
        self.stdin = stdin if stdin is not None else sys.stdin
        self.stdout = stdout if stdout is not None else sys.stdout

    def serve(self) -> int:
        """Read messages until EOF; return how many lines were processed."""
        processed = 0
        for line in self.stdin:
            line = line.strip()
            if not line:
                continue
            processed += 1
            response = self.server.handle_raw(line)
            if response is not None:
                self.stdout.write(response + "\n")
                self.stdout.flush()
        return processed


def run_stdio(server: MCPServer) -> int:
    """Convenience wrapper: serve ``server`` on the real stdin/stdout."""
    return StdioTransport(server).serve()
