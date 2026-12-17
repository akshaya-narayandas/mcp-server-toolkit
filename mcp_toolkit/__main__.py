"""Run the sample server over stdio: ``python -m mcp_toolkit``.

Reads newline-delimited JSON-RPC messages from stdin and writes one JSON
response per line to stdout. Try, for example:

    echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python -m mcp_toolkit
"""

from .sample import build_sample_server
from .transport import run_stdio


def main() -> None:
    run_stdio(build_sample_server())


if __name__ == "__main__":
    main()
