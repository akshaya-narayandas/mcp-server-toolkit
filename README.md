# mcp-server-toolkit

A Model Context Protocol-**style** tool server built from scratch in pure
Python (standard library only, zero dependencies): JSON-RPC 2.0 request
handling, a tool/resource/prompt registry, a JSON-schema-style argument
validator written by hand, an `initialize` capability handshake, and both
in-process and stdio (newline-delimited JSON) transports — plus a small
client and a demo with sample tools.

> **Honest scope:** this is an *educational reimplementation inspired by
> MCP concepts*. It is **not** the official MCP SDK, it is not affiliated
> with the Model Context Protocol project, and it makes no claim of full
> spec compliance or production readiness. It talks to no external
> services and makes no network calls; everything runs locally.

## What it does

- **JSON-RPC 2.0 core** — parses raw JSON (or accepts parsed messages),
  dispatches by method, and returns standard result/error envelopes with
  the standard error codes: `-32700` parse error, `-32600` invalid
  request, `-32601` method not found, `-32602` invalid params, `-32603`
  internal error (plus `-32002` resource not found). Notifications (no
  `id`) get no reply, and batch requests are supported.
- **Methods** — `initialize` (protocol-version negotiation + capability
  advertisement), `ping`, `tools/list`, `tools/call`, `resources/list`,
  `resources/read`, `prompts/list`, `prompts/get`, and the
  `notifications/initialized` / `notifications/cancelled` notifications.
  An optional `require_initialize` mode rejects other methods until the
  handshake completes.
- **Schema validation from scratch** — types (including the Python
  `bool`-is-an-`int` trap), `required`, `enum`/`const`, numeric bounds
  (`minimum`/`maximum`/exclusive/`multipleOf`), string `minLength` /
  `maxLength` / `pattern`, nested objects and arrays (`items`,
  `minItems`/`maxItems`/`uniqueItems`, `additionalProperties`), and
  `allOf`/`anyOf`/`oneOf`/`not`. All problems are collected at once with
  JSON-path locations like `$.address.zip` or `$.tags[1]`.
- **Tool error semantics** — a handler raising `ToolError` becomes a
  normal result with `isError: true` (so a caller/model can react),
  while unknown tools and invalid arguments are protocol errors
  (`-32602`), and unexpected handler exceptions become `-32603` without
  leaking internals.
- **Transports** — in-process (direct calls, great for tests/embedding)
  and stdio (one JSON message per line, blank lines ignored).
- **Client** — auto-incrementing request ids, `ClientError` carrying the
  server's error code/message/data, and convenience wrappers for every
  method.
- **Sample server** — three sample tools (`add`, `text_stats`,
  `convert_temperature`), one sample resource (`notes://welcome`), and
  one sample prompt (`explain_topic`), used by the demo. These are
  illustrative examples, not real integrations.

## Architecture

```mermaid
flowchart LR
    subgraph ClientSide["Client side"]
        Demo["demo.py / your code"]
        Client["Client<br/>ids, wrappers, ClientError"]
        Demo --> Client
    end
    subgraph Transports["Transports"]
        InProc["InProcessTransport<br/>direct calls"]
        Stdio["StdioTransport<br/>newline-delimited JSON"]
    end
    subgraph ServerSide["Server side"]
        Server["MCPServer<br/>JSON-RPC parse + dispatch"]
        Registry["Registry<br/>tools / resources / prompts"]
        Validator["validation.py<br/>schema checker"]
        Handlers["Your handlers<br/>(sample.py in the demo)"]
        Server --> Registry
        Server --> Validator
        Registry --> Handlers
    end
    Client --> InProc --> Server
    External["External process<br/>stdin/stdout"] --> Stdio --> Server
```

## How to run

Requires Python 3.11+. No dependencies to install.

```bash
# One-command demo (in-process client against the sample server)
python -m mcp_toolkit.demo

# Sample server over stdio (newline-delimited JSON-RPC)
echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python -m mcp_toolkit

# Tests
python -m unittest discover -s tests -v
```

## Example usage

```python
from mcp_toolkit import Client, build_sample_server

client = Client(build_sample_server())
client.initialize()
print([tool["name"] for tool in client.list_tools()])
# ['add', 'text_stats', 'convert_temperature']

result = client.call_tool("add", {"a": 2, "b": 3})
print(result)
# {'content': [{'type': 'text', 'text': '{"sum": 5}'}], 'isError': False}
```

Registering your own tool:

```python
from mcp_toolkit import MCPServer

server = MCPServer(name="my-server", version="0.1.0")

@server.tool(
    "double",
    "Double a number.",
    {
        "type": "object",
        "properties": {"n": {"type": "number"}},
        "required": ["n"],
        "additionalProperties": False,
    },
)
def double(arguments):
    return {"value": arguments["n"] * 2}
```

## Demo output

Real captured output of `python -m mcp_toolkit.demo`:

```text
mcp-server-toolkit demo (educational reimplementation, not the official MCP SDK)
initialize -> protocolVersion: "2025-03-26"
initialize -> serverInfo: {"name": "mcp-server-toolkit-sample", "version": "0.1.0"}
initialize -> capabilities: ["prompts", "resources", "tools"]
tools/list -> tool names: ["add", "text_stats", "convert_temperature"]
tools/call add {a: 2, b: 3}: {"content": [{"text": "{\"sum\": 5}", "type": "text"}], "isError": false}
tools/call text_stats: {"content": [{"text": "{\"characters\": 40, \"top_words\": [{\"count\": 3, \"word\": \"tools\"}, {\"count\": 1, \"word\": \"resources\"}], \"unique_words\": 4, \"words\": 6}", "type": "text"}], "isError": false}
tools/call convert_temperature 100C -> F: {"content": [{"text": "{\"unit\": \"fahrenheit\", \"value\": 212.0}", "type": "text"}], "isError": false}
tools/call convert_temperature same unit (tool error): {"content": [{"text": "source and target unit are both 'celsius'; nothing to convert", "type": "text"}], "isError": true}
resources/list -> uris: ["notes://welcome"]
resources/read notes://welcome -> first line: Welcome to the mcp-server-toolkit sample server.
prompts/list -> names: ["explain_topic"]
prompts/get explain_topic: [{"content": {"text": "Explain JSON-RPC in plain language for a new intern.", "type": "text"}, "role": "user"}]
tools/call add with a string (invalid params): {"code": -32602, "data": {"errors": ["$.a: expected number, got string"]}, "message": "Invalid arguments for tool 'add'"}
unknown method (method not found): {"code": -32601, "message": "Method not found: tools/unknown_method"}
notifications/cancelled sent -> no response (by design)
ping: {}
Demo finished OK.
```

## Tests

55 tests (`python -m unittest discover -s tests -v`), covering:

- every validator keyword kind, nested object/array error paths,
  composition (`anyOf`/`oneOf`/`allOf`/`not`), and edge cases like
  `bool` vs `integer` and `NaN`;
- the handshake (including version negotiation and
  `require_initialize`), `ping`, tools/resources/prompts happy paths;
- failure modes: malformed JSON and non-UTF-8 bytes (`-32700`), missing
  method / wrong `jsonrpc` version / boolean id / non-object params
  (`-32600`), unknown method (`-32601`), unknown tool, invalid arguments
  and enum violations (`-32602`), handler exceptions (`-32603`, no
  internals leaked), unknown resource (`-32002`);
- notifications receiving no reply, batch requests (including
  all-notification and empty batches), stdio framing, client error
  propagation and id sequencing, and registry duplicate/name checks.

CI (`.github/workflows/ci.yml`) runs the suite and the demo on Python
3.11 and 3.12 for every push and pull request.

## Project layout

```text
mcp_toolkit/
  errors.py      JSON-RPC error codes, JsonRpcError / ToolError
  validation.py  JSON-schema-style validator (from scratch)
  registry.py    Tool / Resource / Prompt registry
  server.py      MCPServer: parse, dispatch, method implementations
  transport.py   InProcessTransport, StdioTransport
  client.py      Client + ClientError
  sample.py      Sample tools/resource/prompt for the demo
  demo.py        python -m mcp_toolkit.demo
  __main__.py    python -m mcp_toolkit  (sample server over stdio)
tests/           55 unittest tests
```

## Limitations

- Educational reimplementation, **not the official MCP SDK**; only a
  subset of MCP concepts is modelled (no sampling, roots, elicitation,
  subscriptions/list-changed notifications, pagination cursors, or
  HTTP/SSE transport).
- The schema validator implements a deliberate subset of JSON Schema
  (no `$ref`, `format`, `patternProperties`, tuple `items`, etc.).
- Single-threaded and synchronous; handlers run inline. No auth, no
  persistence, no external services — by design.
- Tool results are normalised to text content blocks; richer MCP
  content types (images, embedded resources) are not modelled beyond
  pass-through of handler-supplied `content`.

## License

MIT — see [LICENSE](LICENSE).
