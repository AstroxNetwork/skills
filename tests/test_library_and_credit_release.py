"""Offline end-to-end checks through the public CLI and MCP dispatchers."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.network_fixtures import getaddrinfo
from tests.test_feedback import TerminalBuffer, cli, ok


class LibraryReleaseTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {
            "HOLYCRAB_CONFIG_DIR": str(self.root / "config"),
            "HOLYCRAB_API_KEY": "fixture-key",
            "HOLYCRAB_NO_UPDATE_CHECK": "1",
        }))
        stack.enter_context(patch.object(cli._owner("startup_maintenance"), "startup_maintenance"))
        stack.enter_context(patch.object(cli.socket, "getaddrinfo", side_effect=getaddrinfo))
        self.send = stack.enter_context(patch.object(cli._owner("send"), "send"))
        self.open_download = stack.enter_context(patch.object(cli._owner("open_download"), "open_download"))

    def invoke(self, *args, fail=False, terminal=False):
        out, err = TerminalBuffer() if terminal else io.StringIO(), io.StringIO()
        with patch.object(cli.sys, "argv", ["holycrab", *args]), redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main()
            except SystemExit as exit_error:
                code = exit_error.code
        if fail:
            self.assertNotEqual(code, 0, args)
            return err.getvalue()
        self.assertEqual(code, 0, (args, err.getvalue()))
        if terminal:
            return out.getvalue()
        value = json.loads(out.getvalue())
        return value["response"]["data"] if "httpStatus" in value else value

    def mcp(self, tool, fail=False, **arguments):
        response = cli.mcp_dispatch({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                     "params": {"name": tool, "arguments": arguments}})
        result = response["result"]
        self.assertEqual(result["isError"], fail, (tool, result))
        return None if fail else result["structuredContent"]

    def last_request(self, method, path):
        self.assertEqual(self.send.call_args.args[:2], (method, path))
        return self.send.call_args.kwargs

    def test_credit_split_and_legacy_balance_do_not_count_grants_twice(self):
        account = dict(credit=100, subscriptionCredit=10, rechargeCredit=20, giftCredit=30,
                       targetedCredit=40, modelTargetedCredit=50, couponBalances=[
                           dict(grantId="credit-batch-1", remainingCredit=40, modelIds=[]),
                           dict(grantId="credit-batch-2", remainingCredit=50, modelIds=["a", "b"])])
        self.send.return_value = ok(account)
        for data in (self.invoke("credits", "balance"), self.mcp("account_get")):
            self.assertEqual(data["totalCredit"], 150)
            for key in account:
                self.assertEqual(data[key], account[key])
        text = self.invoke("credits", "balance", terminal=True)
        for value in ("Subscription", "Top-up", "Bonus", "Universal", "Dedicated", "150"):
            self.assertIn(value, text)
        self.send.return_value = ok(dict(account, modelTargetedCredit=0))
        self.assertEqual(self.mcp("account_get")["totalCredit"], 100)
        del account["modelTargetedCredit"]
        self.send.return_value = ok(account)
        self.assertEqual(self.mcp("account_get")["totalCredit"], 150)
        self.send.return_value = ok({"credit": 100})
        legacy = self.invoke("credits", "balance")
        self.assertEqual(legacy["credit"], 100)
        self.assertIsNone(legacy.get("subscriptionCredit"))

    def test_generation_quote_uses_model_availability_without_account_lookup(self):
        quote = {"frozenCredit": 21, "modelAvailableCredit": 12}
        self.send.return_value = ok(quote)
        data = self.mcp("generation_estimate", kind="video", request={"model": "happywan", "prompt": "clouds"})
        self.assertEqual(data["estimate"], quote)
        self.send.assert_called_once()
        self.last_request("POST", "/api/tasks/happywan-generation/freeze-credit")

    def test_frame_is_opt_in_and_outside_regular_output_indices(self):
        video, frame = "https://cdn.example/clip.mp4", "https://cdn.example/tail.jpg"
        self.send.return_value = ok(dict(uniqId="T1", model="happywan-prime", step=2,
                                         videoUrl=video, lastFrameUrl=frame))
        self.assertEqual(self.invoke("tasks", "get", "T1")["lastFrameUrl"], frame)
        self.assertEqual(self.mcp("generation_get", taskId="T1")["lastFrameUrl"], frame)
        destination = self.root / "result"

        def read(url):
            stream = io.BytesIO(b"clip" if url == video else b"tail")
            stream.headers = {"Content-Length": "4"}
            return stream

        self.open_download.side_effect = read
        args = ["download", "T1", "--output", str(destination)]
        self.invoke(*args)
        self.assertEqual(destination.read_bytes(), b"clip")
        self.open_download.assert_called_once_with(video)
        self.invoke(*args, "--last-frame", fail=True)
        self.invoke(*args, "--index", "1", "--force", fail=True)
        self.assertEqual(destination.read_bytes(), b"clip")
        self.invoke(*args, "--last-frame", "--force")
        self.assertEqual(destination.read_bytes(), b"tail")
        self.mcp("generation_download", taskId="T1", output=str(destination), force=True, lastFrame=True)
        self.mcp("generation_download", taskId="T1", output=str(destination), force=True)
        self.assertEqual([call.args[0] for call in self.open_download.call_args_list], [video, frame, frame, video])
        self.assertEqual(destination.read_bytes(), b"clip")
        self.assertFalse(list(self.root.glob("*.part")))

    def test_missing_or_untrusted_frame_never_falls_back_to_video(self):
        destination = self.root / "frame"
        for frame in (None, "", "http://127.0.0.1/frame"):
            self.send.return_value = ok(dict(uniqId="T1", step=2, model="happywan",
                                             videoUrl="https://cdn.example/clip.mp4", lastFrameUrl=frame))
            self.invoke("download", "T1", "--output", str(destination), "--last-frame", fail=True)
            self.last_request("GET", "/api/tasks/T1")
        self.assertEqual(self.send.call_count, 3)
        self.open_download.assert_not_called()
        self.assertFalse(destination.exists())

    def test_task_filters_keep_pagination_dates_type_and_task_tags(self):
        self.send.return_value = ok({"total": 1, "records": [{"uniqId": "T", "taskTags": ["蓝"]}]})
        folder = "9007199254740993"
        results = [self.invoke("tasks", "list", "--tag-id", "8", "--folder-id", folder,
                               "--page", "2", "--page-size", "7", "--type", "VIDEO",
                               "--start-date", "2026-11-01", "--end-date", "2026-11-02"),
                   self.mcp("generation_list", tagId="8", folderId=folder, page=2, pageSize=7, taskType="VIDEO",
                            startDate="2026-11-01", endDate="2026-11-02")]
        self.assertEqual(self.send.call_count, 2)
        for result, request in zip(results, self.send.call_args_list):
            self.assertEqual(result["records"][0]["taskTags"], ["蓝"])
            self.assertEqual(request.args[:2], ("GET", "/api/tasks"))
            self.assertEqual(dict(request.kwargs["query"]), {
                "tagId": "8", "folder_id": folder, "page": "2", "pageSize": "7", "taskType": "VIDEO",
                "startDate": "2026-11-01", "endDate": "2026-11-02"})
        self.invoke("tasks", "list", "--untagged")
        query = dict(self.last_request("GET", "/api/tasks")["query"])
        self.assertEqual(query["untagged"], "true")
        self.assertNotIn("tagId", query)

    def test_asset_root_search_and_specific_folder_are_distinct(self):
        self.send.return_value = ok({"total": 0, "records": []})
        for args, scope in (([], "root"), (["--root"], "root"), (["--all"], None), (["--name", "舟"], None)):
            data = self.invoke("assets", "list", *args)
            self.assertEqual(data["records"], [])
            query = dict(self.last_request("GET", "/api/user-assets")["query"])
            self.assertEqual(query.get("folder_scope"), scope)
            self.assertNotIn("folder_id", query)
        self.invoke("assets", "list", "--type", "AUDIO", "--folder-id", "6", "--name", "蓝 & 绿",
                    "--tag", "A", "--tag", "B", "--page", "3", "--page-size", "2")
        query = self.last_request("GET", "/api/user-assets")["query"]
        self.assertCountEqual(query, [("page", "3"), ("pageSize", "2"), ("name", "蓝 & 绿"),
                                      ("asset_type", "2"), ("folder_id", "6"), ("tags", "A"), ("tags", "B")])

    def test_asset_and_task_taxonomies_and_membership_are_separate(self):
        for kind, code, base in (("task", "1", "/api/tasks"), ("asset", "0", "/api/user-assets")):
            self.send.return_value = ok([{"id": 1, "name": "Fixture"}])
            for command, tool, endpoint, key in (("tags", "tag_list", "/api/user-tags", "tag_type"),
                                                  ("folders", "folder_list", "/api/user-folders", "folder_type")):
                self.invoke(command, "list", "--kind", kind)
                self.assertEqual(dict(self.last_request("GET", endpoint)["query"])[key], code)
                self.mcp(tool, kind=kind)
                self.assertEqual(dict(self.last_request("GET", endpoint)["query"])[key], code)
            self.send.return_value = ok({"id": 6, "name": "Fixture", "folder_type": int(code)})
            path = base + "/ABC123/folder"
            self.invoke("folders", "move", "--kind", kind, "--item", "ABC123", "--folder-id", "6")
            self.assertEqual(self.last_request("PUT", path)["payload"], {"folder_id": 6})
            self.mcp("folder_current", kind=kind, itemId="ABC123")
            self.last_request("GET", path)
            self.send.return_value = ok(None)
            self.invoke("folders", "clear", "--kind", kind, "--item", "ABC123")
            self.last_request("DELETE", path)
            self.mcp("folder_current", kind=kind, itemId="ABC123")
            self.last_request("GET", path)

    def test_folder_lifecycle_descending_order_and_confirmed_delete(self):
        path = "/api/user-folders"
        self.send.return_value = ok({"id": 6, "name": "舟", "folder_type": 0})
        self.invoke("folders", "create", "--kind", "asset", "--name", "舟")
        self.assertEqual(self.last_request("POST", path)["payload"], {"name": "舟", "folder_type": 0})
        self.mcp("folder_get", folderId="6")
        self.last_request("GET", path + "/6")
        self.invoke("folders", "rename", "6", "--name", "船")
        self.assertEqual(self.last_request("PUT", path + "/6")["payload"], {"name": "船"})
        self.send.return_value = ok(None)
        self.invoke("folders", "sort", "--ids", "6", "5", "7")
        order = self.last_request("PUT", path + "/sort-order")["payload"]
        self.assertEqual([item["id"] for item in sorted(order, key=lambda item: -item["sort_order"])], [6, 5, 7])
        self.assertEqual(len({item["sort_order"] for item in order}), 3)
        self.send.reset_mock()
        self.invoke("folders", "delete", "6", "--confirm")
        self.send.assert_called_once()
        self.last_request("DELETE", path + "/6")

    def test_invalid_or_unconfirmed_actions_do_not_reach_transport(self):
        for args in (["folders", "delete", "6"], ["folders", "sort", "--ids", "7", "7"],
                     ["tasks", "list", "--tag-id", "1", "--untagged"], ["tasks", "list", "--tag-id", "0"],
                     ["assets", "list", "--root", "--folder-id", "1"], ["folders", "get", "9223372036854775808"],
                     ["download", "T1", "--last-frame", "--index", "0", "--output", str(self.root / "frame")]):
            self.invoke(*args, fail=True)
        self.mcp("folder_delete", folderId="6", confirmed=False, fail=True)
        self.mcp("folder_move", itemId="../bad", folderId="6", kind="task", fail=True)
        self.mcp("folder_sort", ids=["1", "1"], fail=True)
        self.mcp("generation_list", tagId="3", untagged=True, fail=True)
        self.mcp("generation_download", taskId="T1", output=str(self.root / "frame"), lastFrame=True, index=0, fail=True)
        self.send.assert_not_called()
        self.open_download.assert_not_called()

    def test_mcp_asset_list_preserves_public_metadata_and_repeated_tag_parameters(self):
        self.send.return_value = ok({"total": 1, "current": 2, "records": [
            {"uniqId": "A001", "arkAssetId": "internal", "tags": ["A", "B", {"raw": "internal"}],
             "step": "UPLOADED_TO_ARK", "assetType": "Video", "metadataStatus": "READY"}]})
        page = self.mcp("asset_list", status="1", assetType="VIDEO", tags=["A", "B"], page=2, pageSize=7)
        self.assertEqual(page["records"][0]["tags"], ["A", "B"])
        self.assertEqual(page["records"][0]["uniqId"], "A001")
        self.assertEqual(page["records"][0]["metadataStatus"], "READY")
        self.assertNotIn("internal", json.dumps(page))
        query = self.last_request("GET", "/api/user-assets")["query"]
        self.assertCountEqual(query, [("page", "2"), ("pageSize", "7"), ("status", "1"), ("asset_type", "1"),
                                      ("tags", "A"), ("tags", "B")])
        self.send.reset_mock()
        self.mcp("asset_list", status=1, fail=True)
        self.mcp("asset_list", all=True, root=True, fail=True)
        self.mcp("asset_list", pageSize=101, fail=True)
        self.mcp("asset_list", tags=["   "], fail=True)
        self.send.assert_not_called()

    def test_mcp_folder_ids_round_trip_without_javascript_precision_loss(self):
        folder_id = 9007199254740993
        self.send.return_value = ok({"id": folder_id, "name": "Summer", "folder_type": 1})
        folder = self.mcp("folder_create", kind="task", name="Summer")
        self.assertEqual(folder["id"], str(folder_id))
        self.mcp("folder_move", kind="task", itemId="T1", folderId=folder["id"])
        self.assertEqual(self.last_request("PUT", "/api/tasks/T1/folder")["payload"], {"folder_id": folder_id})
        self.send.return_value = ok(None)
        self.mcp("folder_delete", folderId=folder["id"], confirmed=True)
        self.last_request("DELETE", f"/api/user-folders/{folder_id}")

    def test_failed_move_does_not_attempt_clear_retry_or_delete(self):
        self.send.return_value = 404, {"code": 404, "message": "Folder not found"}
        self.mcp("folder_move", kind="asset", itemId="A1", folderId="4", fail=True)
        self.send.assert_called_once()
        self.last_request("PUT", "/api/user-assets/A1/folder")

    def test_current_folder_absence_includes_non_null_jackson_envelope(self):
        # User ApiResult omits "data" for null associations.
        for response in ((200, {"code": 200}), ok(None)):
            self.send.return_value = response
            self.assertEqual(self.invoke("folders", "current", "--kind", "asset", "--item", "A1"),
                             {"folder": None})
            self.assertEqual(self.mcp("folder_current", kind="task", itemId="T1"), {"folder": None})

    def test_wait_and_mcp_hide_signed_frame_but_download_uses_original(self):
        frame = "https://cdn.example/tail.jpg?X-Amz-Signature=temporary"
        self.send.return_value = ok(dict(uniqId="T1", model="happywan", step=2,
                                         videoUrl="https://cdn.example/out.mp4", lastFrameUrl=frame))
        data = self.invoke("tasks", "wait", "T1", "--timeout", "0")
        self.assertIn("lastFrameUrl", data)
        self.assertNotIn("temporary", json.dumps(data))
        self.assertNotIn("temporary", json.dumps(self.mcp("generation_get", taskId="T1")))
        self.assertIn("--last-frame", self.invoke("tasks", "get", "T1", terminal=True))
        stream = io.BytesIO(b"tail")
        stream.headers = {"Content-Length": "4"}
        self.open_download.return_value = stream
        self.invoke("download", "T1", "--output", str(self.root / "frame"), "--last-frame")
        self.open_download.assert_called_once_with(frame)
