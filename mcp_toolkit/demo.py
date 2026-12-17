"""One-command demo: ``python -m mcp_toolkit.demo``.

Builds the sample server, talks to it with the in-process client, and
prints the handshake, tool discovery, a few tool calls, a resource read,
a prompt lookup, and how protocol errors are reported. Everything runs
locally; there are no external services or network calls.
"""

from __future__ import annotations

import json

from .client import Client, ClientError
from .sample import build_sample_server


def _show(label: str, value) -> None:
    print(f"{label}: {json.dumps(value, sort_keys=True)}")


def main() -> None:
    print("mcp-server-toolkit demo (educational reimplementation, not the official MCP SDK)")
    client = Client(build_sample_server())

    handshake = client.initialize()
    _show("initialize -> protocolVersion", handshake["protocolVersion"])
    _show("initialize -> serverInfo", handshake["serverInfo"])
    _show("initialize -> capabilities", sorted(handshake["capabilities"]))

    tools = client.list_tools()
    _show("tools/list -> tool names", [tool["name"] for tool in tools])

    _show("tools/call add {a: 2, b: 3}", client.call_tool("add", {"a": 2, "b": 3}))
    _show(
        "tools/call text_stats",
        client.call_tool(
            "text_stats",
            {"text": "tools tools tools, resources and prompts", "top_n": 2},
        ),
    )
    _show(
        "tools/call convert_temperature 100C -> F",
        client.call_tool(
            "convert_temperature",
            {"value": 100, "from_unit": "celsius", "to_unit": "fahrenheit"},
        ),
    )
    _show(
        "tools/call convert_temperature same unit (tool error)",
        client.call_tool(
            "convert_temperature",
            {"value": 20, "from_unit": "celsius", "to_unit": "celsius"},
        ),
    )

    _show(
        "resources/list -> uris",
        [resource["uri"] for resource in client.list_resources()],
    )
    note = client.read_resource("notes://welcome")["contents"][0]["text"]
    print("resources/read notes://welcome -> first line:", note.splitlines()[0])

    _show(
        "prompts/list -> names",
        [prompt["name"] for prompt in client.list_prompts()],
    )
    _show(
        "prompts/get explain_topic",
        client.get_prompt(
            "explain_topic", {"topic": "JSON-RPC", "audience": "a new intern"}
        )["messages"],
    )

    try:
        client.call_tool("add", {"a": "two", "b": 3})
    except ClientError as exc:
        _show(
            "tools/call add with a string (invalid params)",
            {"code": exc.code, "message": exc.message, "data": exc.data},
        )
    try:
        client.request("tools/unknown_method")
    except ClientError as exc:
        _show(
            "unknown method (method not found)",
            {"code": exc.code, "message": exc.message},
        )

    client.notify("notifications/cancelled", {"requestId": 99})
    print("notifications/cancelled sent -> no response (by design)")
    _show("ping", client.ping())
    print("Demo finished OK.")


if __name__ == "__main__":
    main()
