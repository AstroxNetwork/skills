from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from tests.account_fixture import connected_account
from pathlib import Path
from unittest.mock import patch


SCRIPT_PATH = Path(__file__).parents[1] / "holycrab" / "scripts" / "holycrab_cli.py"
SPEC = importlib.util.spec_from_file_location("holycrab_mcp", SCRIPT_PATH)
assert SPEC and SPEC.loader
holycrab = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(holycrab)


class McpProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(
            os.environ,
            {
                "HOLYCRAB_CONFIG_DIR": self.temp.name,
                "HOLYCRAB_API_KEY": "test-secret",
                "HOLYCRAB_NO_UPDATE_CHECK": "1",
            },
            clear=False,
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_initialize_returns_server_capabilities(self) -> None:
        response = holycrab.mcp_dispatch(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
            }
        )
        self.assertEqual(response["id"], 1)
        self.assertEqual(response["result"]["serverInfo"]["name"], "holycrab-local")
        self.assertEqual(response["result"]["protocolVersion"], "2025-11-25")
        self.assertIn("tools", response["result"]["capabilities"])

    def test_initialize_falls_back_for_unknown_protocol(self) -> None:
        response = holycrab.mcp_dispatch(
            {"jsonrpc": "2.0", "id": 9, "method": "initialize", "params": {"protocolVersion": "unknown"}}
        )
        self.assertEqual(response["result"]["protocolVersion"], "2025-11-25")

    def test_initialize_rejects_non_object_params_without_raising(self) -> None:
        response = holycrab.mcp_dispatch(
            {"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": "bad"}
        )
        self.assertEqual(response["error"]["code"], -32602)

    def test_tools_list_is_small_and_has_no_raw_request_tool(self) -> None:
        response = holycrab.mcp_dispatch(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        )
        names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertIn("generation_create", names)
        self.assertIn("generation_get", names)
        self.assertNotIn("request", names)
        self.assertEqual(names, {"account_get", "capabilities_list", "capability_get",
                                "generation_estimate", "generation_create", "generation_get", "generation_list",
                                "generation_attempt_list", "generation_attempt_get", "cli_status",
                                "real_human_authorization_start", "real_human_authorization_get",
                                "real_human_groups_list", "real_human_group_rename",
                                "real_human_group_delete", "real_human_assets_list",
                                "real_human_asset_delete", "asset_upload_prepare", "asset_upload_execute",
                                "asset_get", "asset_upload_plan_get", "asset_metadata_retry",
                                "skills_list", "skill_get", "workflow_list", "workflow_prepare", "workflow_get",
                                "workflow_estimate", "workflow_run_next", "generation_download",
                                "media_doctor", "media_compose", "asset_list", "tag_list", "folder_list",
                                "folder_current", "folder_move", "folder_clear", "folder_create", "folder_delete",
                                "folder_rename", "folder_get", "folder_sort"})

    def test_delete_tools_require_confirmation_and_are_destructive(self) -> None:
        response = holycrab.mcp_dispatch(
            {"jsonrpc": "2.0", "id": 20, "method": "tools/list", "params": {}}
        )
        tools = {item["name"]: item for item in response["result"]["tools"]}
        for name in ("real_human_group_delete", "real_human_asset_delete", "folder_delete"):
            with self.subTest(name=name):
                self.assertIn("confirmed", tools[name]["inputSchema"]["required"])
                self.assertEqual(tools[name]["inputSchema"]["properties"]["confirmed"]["type"], "boolean")
                self.assertTrue(tools[name]["annotations"]["destructiveHint"])
                self.assertFalse(tools[name]["annotations"]["idempotentHint"])

    def test_removed_direct_upload_tool_is_not_advertised(self) -> None:
        response = holycrab.mcp_dispatch(
            {"jsonrpc": "2.0", "id": 22, "method": "tools/list", "params": {}}
        )
        names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertNotIn("asset_upload", names)
        self.assertIn("asset_upload_prepare", names)
        self.assertIn("asset_upload_execute", names)

    def test_removed_direct_upload_calls_fail_without_network(self) -> None:
        with patch.object(holycrab._owner("send"), "send") as send, \
                patch.object(holycrab._owner("open_presigned_upload"), "open_presigned_upload") as upload:
            response = holycrab.mcp_dispatch({
                "jsonrpc": "2.0", "id": 23, "method": "tools/call",
                "params": {"name": "asset_upload", "arguments": {"file": "unused.jpg"}},
            })
        self.assertTrue(response["result"]["isError"])
        self.assertIn("Unknown MCP tool: asset_upload", response["result"]["content"][0]["text"])
        send.assert_not_called()
        upload.assert_not_called()

    @connected_account
    def test_capability_get_returns_public_schema_without_api_routes(self) -> None:
        response = holycrab.mcp_dispatch(
            {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {
                    "name": "capability_get",
                    "arguments": {"model": "seedream-5-0-pro-260628"},
                },
            }
        )
        result = response["result"]
        self.assertFalse(result["isError"])
        content = json.loads(result["content"][0]["text"])
        self.assertNotIn("endpoints", content)
        self.assertIn("requestSchema", content)
        self.assertEqual(content["capabilitySnapshotVersion"], "2026-12-11")
        self.assertIn("1K", content["sizes"])

    @connected_account
    def test_capabilities_list_identifies_the_versioned_snapshot(self) -> None:
        result = holycrab.mcp_tool_call("capabilities_list", {})
        self.assertEqual(result["snapshotVersion"], "2026-12-11")
        self.assertEqual(result["publishedAt"], "2026-12-11")
        self.assertGreater(len(result["models"]), 0)

    def test_generation_create_without_confirmation_only_returns_estimate(self) -> None:
        params = {
            "name": "generation_create",
            "arguments": {
                "kind": "image",
                "request": {
                    "model": "seedream-5-0-lite-260128",
                    "prompt": "a crab",
                    "size": "2k",
                },
                "confirmed": False,
                "attemptId": "quote-attempt",
            },
        }
        with patch.object(holycrab._owner("send"),
            "send",
            return_value=(200, {"code": 0, "data": {"frozenCredit": 5}}),
        ) as send:
            response = holycrab.mcp_dispatch(
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": params}
            )
        self.assertFalse(response["result"]["isError"])
        self.assertIn("confirmationRequired", response["result"]["structuredContent"])
        self.assertNotIn("endpoint", response["result"]["structuredContent"])
        self.assertEqual(send.call_count, 1)

    def test_confirmed_generation_requires_stable_attempt_id(self) -> None:
        arguments = {
            "kind": "image",
            "request": {"model": "seedream-5-0-lite-260128", "prompt": "a crab", "size": "2k"},
            "confirmed": True,
        }
        with patch.object(holycrab._owner("send"), "send") as send:
            response = holycrab.mcp_dispatch(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "generation_create", "arguments": arguments},
                }
            )
        self.assertTrue(response["result"]["isError"])
        self.assertIn("Missing required tool argument", response["result"]["content"][0]["text"])
        send.assert_not_called()

    def test_same_mcp_attempt_id_cannot_create_twice(self) -> None:
        arguments = {
            "kind": "image",
            "request": {"model": "seedream-5-0-lite-260128", "prompt": "a crab", "size": "2k"},
            "confirmed": True,
            "attemptId": "mcp-attempt-1",
        }
        replies = [
            (200, {"code": 0, "data": {"frozenCredit": 5}}),
            (200, {"code": 0, "data": {"uniqId": "task1"}}),
        ]
        with patch.object(holycrab._owner("send"), "send", side_effect=replies) as send:
            first = holycrab.mcp_dispatch(
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "generation_create", "arguments": arguments}}
            )
            second = holycrab.mcp_dispatch(
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "generation_create", "arguments": arguments}}
            )
        self.assertFalse(first["result"]["isError"])
        self.assertTrue(second["result"]["isError"])
        self.assertEqual(send.call_count, 2)

    def test_generation_create_schema_requires_attempt_id(self) -> None:
        response = holycrab.mcp_dispatch(
            {"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": {}}
        )
        tool = next(item for item in response["result"]["tools"] if item["name"] == "generation_create")
        self.assertIn("attemptId", tool["inputSchema"]["required"])

    def test_malformed_tool_arguments_return_error_without_raising(self) -> None:
        response = holycrab.mcp_dispatch(
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {"name": "generation_estimate", "arguments": {"kind": "video", "request": "bad"}},
            }
        )
        self.assertTrue(response["result"]["isError"])
        self.assertIn("request must be an object", response["result"]["content"][0]["text"])

    def test_mcp_task_result_omits_private_and_internal_backend_fields(self) -> None:
        backend = {
            "code": 0,
            "data": {
                "uniqId": "task1",
                "step": 2,
                "imageUrls": ["https://cdn.example/result.jpg"],
                "provider": "internal-provider",
                "request": {"prompt": "private prompt"},
            },
        }
        with patch.object(holycrab._owner("send"), "send", return_value=(200, backend)):
            response = holycrab.mcp_dispatch(
                {
                    "jsonrpc": "2.0",
                    "id": 9,
                    "method": "tools/call",
                    "params": {"name": "generation_get", "arguments": {"taskId": "task1"}},
                }
            )
        content = response["result"]["structuredContent"]
        self.assertEqual(content["uniqId"], "task1")
        self.assertNotIn("provider", content)
        self.assertNotIn("request", content)


if __name__ == "__main__":
    unittest.main()
