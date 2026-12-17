"""Sample tools, resource and prompt used by the demo and stdio entry point.

These are small, self-contained examples (no external services) chosen to
exercise different corners of the schema validator: required numbers,
enums with bounds, and free-form text.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from .errors import ToolError
from .server import MCPServer

_WELCOME_NOTE = (
    "Welcome to the mcp-server-toolkit sample server.\n"
    "It exposes three sample tools (add, text_stats, convert_temperature),\n"
    "this note as a resource, and one prompt template. Everything runs\n"
    "locally with the Python standard library only."
)


def _add(arguments: dict[str, Any]) -> dict[str, Any]:
    return {"sum": arguments["a"] + arguments["b"]}


def _text_stats(arguments: dict[str, Any]) -> dict[str, Any]:
    text = arguments["text"]
    words = re.findall(r"[A-Za-z0-9']+", text.lower())
    counts = Counter(words)
    top = [
        {"word": word, "count": count}
        for word, count in counts.most_common(arguments.get("top_n", 3))
    ]
    return {
        "characters": len(text),
        "words": len(words),
        "unique_words": len(counts),
        "top_words": top,
    }


def _convert_temperature(arguments: dict[str, Any]) -> dict[str, Any]:
    value = arguments["value"]
    source = arguments["from_unit"]
    target = arguments["to_unit"]
    if source == target:
        raise ToolError(f"source and target unit are both {source!r}; nothing to convert")
    celsius = {"celsius": value, "fahrenheit": (value - 32) * 5 / 9,
               "kelvin": value - 273.15}[source]
    converted = {"celsius": celsius, "fahrenheit": celsius * 9 / 5 + 32,
                 "kelvin": celsius + 273.15}[target]
    return {"value": round(converted, 4), "unit": target}


def build_sample_server() -> MCPServer:
    """Return a server pre-loaded with the sample tools/resource/prompt."""
    server = MCPServer(
        name="mcp-server-toolkit-sample",
        version="0.1.0",
        instructions="Sample server with three tools, one resource, one prompt.",
    )
    server.register_tool(
        "add",
        "Add two numbers and return their sum.",
        {
            "type": "object",
            "properties": {
                "a": {"type": "number"},
                "b": {"type": "number"},
            },
            "required": ["a", "b"],
            "additionalProperties": False,
        },
        _add,
    )
    server.register_tool(
        "text_stats",
        "Count characters, words and the most frequent words in a text.",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "minLength": 1},
                "top_n": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        _text_stats,
    )
    unit_schema = {"type": "string", "enum": ["celsius", "fahrenheit", "kelvin"]}
    server.register_tool(
        "convert_temperature",
        "Convert a temperature between celsius, fahrenheit and kelvin.",
        {
            "type": "object",
            "properties": {
                "value": {"type": "number"},
                "from_unit": unit_schema,
                "to_unit": unit_schema,
            },
            "required": ["value", "from_unit", "to_unit"],
            "additionalProperties": False,
        },
        _convert_temperature,
    )
    server.register_resource(
        "notes://welcome",
        "Welcome note",
        "A short note describing this sample server.",
        lambda: _WELCOME_NOTE,
    )
    server.register_prompt(
        "explain_topic",
        "Ask for a plain-language explanation of a topic.",
        [
            {"name": "topic", "description": "What to explain", "required": True},
            {"name": "audience", "description": "Who it is for", "required": False},
        ],
        lambda args: (
            f"Explain {args['topic']} in plain language"
            + (f" for {args['audience']}." if args.get("audience") else ".")
        ),
    )
    return server
