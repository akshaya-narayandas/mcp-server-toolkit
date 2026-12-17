import json
import unittest

from mcp_toolkit.errors import ToolError
from mcp_toolkit.sample import build_sample_server
from mcp_toolkit.server import MCPServer


def request(method, params=None, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


class HandshakeTests(unittest.TestCase):
    def setUp(self):
        self.server = build_sample_server()

    def test_initialize_returns_capabilities_and_server_info(self):
        response = self.server.handle_message(
            request(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "test-client", "version": "1.0"},
                },
            )
        )
        result = response["result"]
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertEqual(set(result["capabilities"]), {"tools", "resources", "prompts"})
        self.assertEqual(result["serverInfo"]["name"], "mcp-server-toolkit-sample")
        self.assertTrue(self.server.initialized)
        self.assertEqual(self.server.client_info["name"], "test-client")

    def test_initialize_negotiates_unknown_version_down(self):
        response = self.server.handle_message(
            request("initialize", {"protocolVersion": "1999-01-01"})
        )
        self.assertEqual(response["result"]["protocolVersion"], "2025-03-26")

    def test_initialize_rejects_non_string_version(self):
        response = self.server.handle_message(
            request("initialize", {"protocolVersion": 20250326})
        )
        self.assertEqual(response["error"]["code"], -32602)

    def test_require_initialize_blocks_tools_until_handshake(self):
        server = MCPServer(require_initialize=True)
        blocked = server.handle_message(request("tools/list"))
        self.assertEqual(blocked["error"]["code"], -32000)
        server.handle_message(request("initialize", {"protocolVersion": "2025-03-26"}))
        allowed = server.handle_message(request("tools/list", request_id=2))
        self.assertIn("result", allowed)

    def test_ping(self):
        response = self.server.handle_message(request("ping"))
        self.assertEqual(response["result"], {})


class ProtocolErrorTests(unittest.TestCase):
    def setUp(self):
        self.server = build_sample_server()

    def test_malformed_json_is_parse_error(self):
        response = json.loads(self.server.handle_raw("{not json"))
        self.assertEqual(response["error"]["code"], -32700)
        self.assertIsNone(response["id"])
        response = json.loads(self.server.handle_raw(b"\xff\xfe{"))
        self.assertEqual(response["error"]["code"], -32700)

    def test_missing_method_is_invalid_request(self):
        response = self.server.handle_message({"jsonrpc": "2.0", "id": 7})
        self.assertEqual(response["error"]["code"], -32600)
        self.assertEqual(response["id"], 7)

    def test_structurally_invalid_requests_are_invalid_request(self):
        cases = [
            {"jsonrpc": "1.0", "id": 1, "method": "ping"},  # wrong version
            "ping",  # not an object
            {"jsonrpc": "2.0", "id": True, "method": "ping"},  # boolean id
            {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": [1, 2]},
            {"jsonrpc": "2.0", "id": 1, "method": ""},  # empty method
        ]
        for case in cases:
            with self.subTest(case=case):
                response = self.server.handle_message(case)
                self.assertEqual(response["error"]["code"], -32600)

    def test_unknown_method_is_method_not_found(self):
        response = self.server.handle_message(request("tools/nope"))
        self.assertEqual(response["error"]["code"], -32601)
        self.assertIn("tools/nope", response["error"]["message"])

    def test_notification_gets_no_response(self):
        self.assertIsNone(
            self.server.handle_message(
                {"jsonrpc": "2.0", "method": "notifications/initialized"}
            )
        )
        self.assertIsNone(
            self.server.handle_raw(
                '{"jsonrpc":"2.0","method":"notifications/cancelled",'
                '"params":{"requestId":3}}'
            )
        )

    def test_unknown_notification_is_silently_dropped(self):
        self.assertIsNone(
            self.server.handle_message({"jsonrpc": "2.0", "method": "no/such/thing"})
        )

    def test_batch_mixes_results_and_skips_notifications(self):
        batch = [
            request("ping", request_id=1),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request("tools/unknown", request_id=2),
        ]
        responses = self.server.handle_message(batch)
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0]["id"], 1)
        self.assertEqual(responses[1]["error"]["code"], -32601)

    def test_empty_batch_and_all_notification_batch(self):
        self.assertEqual(self.server.handle_message([])["error"]["code"], -32600)
        batch = [{"jsonrpc": "2.0", "method": "notifications/initialized"}]
        self.assertIsNone(self.server.handle_message(batch))


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.server = build_sample_server()

    def call(self, name, arguments=None):
        return self.server.handle_message(
            request("tools/call", {"name": name, "arguments": arguments or {}})
        )

    def test_tools_list_describes_sample_tools(self):
        response = self.server.handle_message(request("tools/list"))
        tools = response["result"]["tools"]
        self.assertEqual(
            [tool["name"] for tool in tools],
            ["add", "text_stats", "convert_temperature"],
        )
        for tool in tools:
            self.assertIn("description", tool)
            self.assertEqual(tool["inputSchema"]["type"], "object")

    def test_tool_call_success_wraps_result_as_text_content(self):
        response = self.call("add", {"a": 2, "b": 3})
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"]), {"sum": 5})

    def test_unknown_or_missing_tool_name_is_invalid_params(self):
        response = self.call("does_not_exist")
        self.assertEqual(response["error"]["code"], -32602)
        self.assertIn("Unknown tool", response["error"]["message"])
        response = self.server.handle_message(request("tools/call", {}))
        self.assertEqual(response["error"]["code"], -32602)

    def test_invalid_arguments_report_schema_errors(self):
        response = self.call("add", {"a": "two"})
        self.assertEqual(response["error"]["code"], -32602)
        errors = response["error"]["data"]["errors"]
        self.assertTrue(any("$.a" in e for e in errors))
        self.assertTrue(any("missing required property 'b'" in e for e in errors))

    def test_enum_violation_is_invalid_params(self):
        response = self.call(
            "convert_temperature",
            {"value": 0, "from_unit": "rankine", "to_unit": "celsius"},
        )
        self.assertEqual(response["error"]["code"], -32602)
        self.assertTrue(
            any("is not one of" in e for e in response["error"]["data"]["errors"])
        )

    def test_tool_error_becomes_is_error_result_not_protocol_error(self):
        response = self.call(
            "convert_temperature",
            {"value": 20, "from_unit": "celsius", "to_unit": "celsius"},
        )
        self.assertNotIn("error", response)
        self.assertTrue(response["result"]["isError"])
        self.assertIn("nothing to convert", response["result"]["content"][0]["text"])

    def test_handler_exception_maps_to_internal_error(self):
        server = MCPServer()

        def boom(arguments):
            raise RuntimeError("secret internals")

        server.register_tool("boom", "Always fails.", {"type": "object"}, boom)
        response = server.handle_message(
            request("tools/call", {"name": "boom", "arguments": {}})
        )
        self.assertEqual(response["error"]["code"], -32603)
        self.assertNotIn("secret internals", json.dumps(response))

    def test_string_tool_result_is_passed_through(self):
        server = MCPServer()
        server.register_tool(
            "greet", "Say hi.", {"type": "object"}, lambda args: "hello"
        )
        response = server.handle_message(
            request("tools/call", {"name": "greet", "arguments": {}})
        )
        self.assertEqual(response["result"]["content"][0]["text"], "hello")

    def test_non_serialisable_tool_result_is_internal_error(self):
        server = MCPServer()
        server.register_tool(
            "weird", "Returns a set.", {"type": "object"}, lambda args: {1, 2}
        )
        response = server.handle_message(
            request("tools/call", {"name": "weird", "arguments": {}})
        )
        self.assertEqual(response["error"]["code"], -32603)

    def test_tool_decorator_registers_handler(self):
        server = MCPServer()

        @server.tool("double", "Double a number.", {"type": "object"})
        def double(arguments):
            return {"value": arguments["n"] * 2}

        response = server.handle_message(
            request("tools/call", {"name": "double", "arguments": {"n": 4}})
        )
        self.assertEqual(
            json.loads(response["result"]["content"][0]["text"]), {"value": 8}
        )


class ResourceAndPromptTests(unittest.TestCase):
    def setUp(self):
        self.server = build_sample_server()

    def test_resources_list_and_read(self):
        listing = self.server.handle_message(request("resources/list"))
        self.assertEqual(
            [r["uri"] for r in listing["result"]["resources"]], ["notes://welcome"]
        )
        read = self.server.handle_message(
            request("resources/read", {"uri": "notes://welcome"}, request_id=2)
        )
        contents = read["result"]["contents"][0]
        self.assertEqual(contents["mimeType"], "text/plain")
        self.assertIn("Welcome", contents["text"])

    def test_unknown_resource_is_resource_not_found(self):
        response = self.server.handle_message(
            request("resources/read", {"uri": "notes://missing"})
        )
        self.assertEqual(response["error"]["code"], -32002)
        self.assertEqual(response["error"]["data"]["uri"], "notes://missing")

    def test_prompts_list_and_get(self):
        listing = self.server.handle_message(request("prompts/list"))
        self.assertEqual(
            [p["name"] for p in listing["result"]["prompts"]], ["explain_topic"]
        )
        got = self.server.handle_message(
            request(
                "prompts/get",
                {"name": "explain_topic", "arguments": {"topic": "JSON-RPC"}},
                request_id=2,
            )
        )
        message = got["result"]["messages"][0]
        self.assertEqual(message["role"], "user")
        self.assertIn("JSON-RPC", message["content"]["text"])

    def test_prompt_missing_required_argument(self):
        response = self.server.handle_message(
            request("prompts/get", {"name": "explain_topic", "arguments": {}})
        )
        self.assertEqual(response["error"]["code"], -32602)
        self.assertEqual(response["error"]["data"]["missing"], ["topic"])

    def test_unknown_prompt_is_invalid_params(self):
        response = self.server.handle_message(
            request("prompts/get", {"name": "nope", "arguments": {}})
        )
        self.assertEqual(response["error"]["code"], -32602)


if __name__ == "__main__":
    unittest.main()
