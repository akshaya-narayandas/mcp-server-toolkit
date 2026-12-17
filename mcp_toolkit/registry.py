"""Registry of tools, resources and prompts a server can expose."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def _check_name(kind: str, name: str) -> None:
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ValueError(
            f"{kind} name {name!r} must start with a letter or digit and "
            "contain only letters, digits, '-' and '_'"
        )


@dataclass
class Tool:
    """A callable tool plus the schema its arguments must satisfy."""

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Any]

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


@dataclass
class Resource:
    """A readable resource identified by URI."""

    uri: str
    name: str
    description: str
    mime_type: str
    reader: Callable[[], str]

    def describe(self) -> dict[str, Any]:
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


@dataclass
class Prompt:
    """A prompt template.

    ``arguments`` is a list of ``{"name", "description", "required"}``
    dictionaries; ``handler`` receives the supplied argument values and
    returns either a string, a list of messages, or a dict with a
    ``messages`` key.
    """

    name: str
    description: str
    arguments: list[dict[str, Any]]
    handler: Callable[[dict[str, Any]], Any]

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "arguments": self.arguments,
        }


@dataclass
class Registry:
    """Holds everything a server exposes, in registration order."""

    tools: dict[str, Tool] = field(default_factory=dict)
    resources: dict[str, Resource] = field(default_factory=dict)
    prompts: dict[str, Prompt] = field(default_factory=dict)

    def register_tool(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        handler: Callable[[dict[str, Any]], Any],
    ) -> Tool:
        _check_name("tool", name)
        if name in self.tools:
            raise ValueError(f"tool {name!r} is already registered")
        if not callable(handler):
            raise ValueError(f"tool {name!r} handler is not callable")
        tool = Tool(name, description, input_schema or {"type": "object"}, handler)
        self.tools[name] = tool
        return tool

    def register_resource(
        self,
        uri: str,
        name: str,
        description: str,
        reader: Callable[[], str],
        mime_type: str = "text/plain",
    ) -> Resource:
        if not isinstance(uri, str) or "://" not in uri:
            raise ValueError(f"resource uri {uri!r} must look like 'scheme://path'")
        if uri in self.resources:
            raise ValueError(f"resource {uri!r} is already registered")
        if not callable(reader):
            raise ValueError(f"resource {uri!r} reader is not callable")
        resource = Resource(uri, name, description, mime_type, reader)
        self.resources[uri] = resource
        return resource

    def register_prompt(
        self,
        name: str,
        description: str,
        arguments: list[dict[str, Any]],
        handler: Callable[[dict[str, Any]], Any],
    ) -> Prompt:
        _check_name("prompt", name)
        if name in self.prompts:
            raise ValueError(f"prompt {name!r} is already registered")
        if not callable(handler):
            raise ValueError(f"prompt {name!r} handler is not callable")
        prompt = Prompt(name, description, list(arguments or []), handler)
        self.prompts[name] = prompt
        return prompt
