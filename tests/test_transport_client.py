import io
import json
import unittest

from mcp_toolkit.client import Client, ClientError
from mcp_toolkit.registry import Registry
from mcp_toolkit.sample import build_sample_server
from mcp_toolkit.transport import InProcessTransport, StdioTransport


class StdioTransportTests(unittest.TestCase):
    def test_stdio_round_trip_skips_blanks_and_notifications(self):
        stdin = io.StringIO(
            "\n"
            '{"jsonrpc":"2.0","id":1,"method":"ping"}\n'
            '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
            '{"jsonrpc":"2.0","id":2,"method":"tools/call",'
            '"params":{"name":"add","arguments":{"a":1,"b":2}}}\n'
        )
        stdout = io.StringIO()
        processed = StdioTransport(build_sample_server(), stdin, stdout).serve()
        lines = stdout.getvalue().strip().splitlines()
        self.assertEqual(processed, 3)
        self.assertEqual(len(lines), 2)  # notification produced no line
        self.assertEqual(json.loads(lines[0])["id"], 1)
        payload = json.loads(lines[1])["result"]["content"][0]["text"]
        self.assertEqual(json.loads(payload), {"sum": 3})

    def test_stdio_reports_parse_errors_and_keeps_serving(self):
        stdin = io.StringIO(
            "this is not json\n"
            '{"jsonrpc":"2.0","id":9,"method":"ping"}\n'
        )
        stdout = io.StringIO()
        StdioTransport(build_sample_server(), stdin, stdout).serve()
        lines = [json.loads(line) for line in stdout.getvalue().strip().splitlines()]
        self.assertEqual(lines[0]["error"]["code"], -32700)
        self.assertEqual(lines[1]["result"], {})

    def test_in_process_transport_raw(self):
        transport = InProcessTransport(build_sample_server())
        response = json.loads(
            transport.send_raw('{"jsonrpc":"2.0","id":"abc","method":"ping"}')
        )
        self.assertEqual(response["id"], "abc")


class ClientTests(unittest.TestCase):
    def test_client_full_session(self):
        client = Client(build_sample_server())
        handshake = client.initialize()
        self.assertEqual(client.protocol_version, handshake["protocolVersion"])
        self.assertEqual(
            [tool["name"] for tool in client.list_tools()],
            ["add", "text_stats", "convert_temperature"],
        )
        result = client.call_tool(
            "convert_temperature",
            {"value": 32, "from_unit": "fahrenheit", "to_unit": "celsius"},
        )
        self.assertEqual(
            json.loads(result["content"][0]["text"]),
            {"value": 0.0, "unit": "celsius"},
        )
        self.assertEqual(client.ping(), {})

    def test_client_raises_client_error_with_code_and_data(self):
        client = Client(build_sample_server())
        with self.assertRaises(ClientError) as ctx:
            client.call_tool("add", {"a": 1})
        self.assertEqual(ctx.exception.code, -32602)
        self.assertIn("errors", ctx.exception.data)

    def test_client_request_ids_increment(self):
        seen = []

        class RecordingTransport:
            def send(self, message):
                seen.append(message["id"])
                return {"jsonrpc": "2.0", "id": message["id"], "result": {}}

        client = Client(RecordingTransport())
        client.ping()
        client.ping()
        self.assertEqual(seen, [1, 2])


class RegistryTests(unittest.TestCase):
    def test_duplicate_tool_name_rejected(self):
        registry = Registry()
        registry.register_tool("add", "Add.", {"type": "object"}, lambda a: {})
        with self.assertRaises(ValueError):
            registry.register_tool("add", "Again.", {"type": "object"}, lambda a: {})

    def test_invalid_tool_name_rejected(self):
        registry = Registry()
        with self.assertRaises(ValueError):
            registry.register_tool("bad name!", "Nope.", {}, lambda a: {})

    def test_invalid_resource_uri_and_duplicate_prompt_rejected(self):
        registry = Registry()
        with self.assertRaises(ValueError):
            registry.register_resource("no-scheme", "X", "Y", lambda: "text")
        registry.register_prompt("explain", "Explain.", [], lambda a: "hi")
        with self.assertRaises(ValueError):
            registry.register_prompt("explain", "Again.", [], lambda a: "hi")


if __name__ == "__main__":
    unittest.main()
