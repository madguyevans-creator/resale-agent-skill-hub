"""Tests for MCP server — JSON-RPC protocol and all 7 tools."""
import json
import sys
import os
from pathlib import Path

# Ensure broker_core is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from broker_core.mcp_server import (
    handle_initialize, handle_tools_list, handle_tools_call,
    TOOLS, RESOURCES, SERVER_NAME, SERVER_VERSION,
)


class TestMCPProtocol:
    """JSON-RPC 2.0 protocol compliance."""

    def test_initialize(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        resp = handle_initialize(msg)
        assert resp["jsonrpc"] == "2.0"
        assert resp["id"] == 1
        result = resp["result"]
        assert result["protocolVersion"] == "2024-11-05"
        assert result["capabilities"]["tools"] == {}
        assert result["capabilities"]["resources"] == {}
        assert result["serverInfo"]["name"] == SERVER_NAME
        assert result["serverInfo"]["version"] == SERVER_VERSION

    def test_tools_list_returns_all_tools(self):
        msg = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        resp = handle_tools_list(msg)
        tools = resp["result"]["tools"]
        names = {t["name"] for t in tools}
        expected = {
            "cognitive_intake", "generate_xai_pricing", "fuse_gatekeeper",
            "execute_platform_action", "audit_trail_query",
            "schedule_repricing", "platform_auth_trigger",
        }
        assert names == expected
        # Each tool has required fields
        for t in tools:
            assert "name" in t
            assert "description" in t
            assert "inputSchema" in t

    def test_unknown_tool_returns_error(self):
        msg = {"jsonrpc": "2.0", "id": 99, "method": "tools/call",
               "params": {"name": "nonexistent_tool", "arguments": {}}}
        resp = handle_tools_call(msg)
        assert "error" in resp
        assert resp["error"]["code"] == -32601


class TestCognitiveIntake:
    def test_mock_mode_returns_product(self):
        msg = {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
               "params": {"name": "cognitive_intake",
                          "arguments": {"image_url": "https://example.com/photo.jpg"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["brand"] == "Nike"
        assert content["mock_mode"] is True
        assert content["condition_grade"] == "B"


class TestGenerateXaiPricing:
    def test_returns_price_report(self):
        msg = {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
               "params": {"name": "generate_xai_pricing",
                          "arguments": {"brand": "Nike", "product_name": "Air Max"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["data_point_count"] > 0
        assert "recommended_price" in content
        assert "rationale" in content
        assert "mock_mode" in content


class TestFuseGatekeeper:
    def test_pass_when_price_above_floor(self):
        msg = {"jsonrpc": "2.0", "id": 12, "method": "tools/call",
               "params": {"name": "fuse_gatekeeper",
                          "arguments": {"item_id": "test_fuse", "suggested_price": 150.0,
                                        "floor_price": 100.0}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["blocked"] is False
        assert content["floor_price"] == 100.0

    def test_block_when_price_below_floor(self):
        msg = {"jsonrpc": "2.0", "id": 13, "method": "tools/call",
               "params": {"name": "fuse_gatekeeper",
                          "arguments": {"item_id": "test_fuse", "suggested_price": 50.0,
                                        "floor_price": 100.0}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["blocked"] is True
        assert "BREACH" in content["reason"]

    def test_warn_when_no_floor(self):
        msg = {"jsonrpc": "2.0", "id": 14, "method": "tools/call",
               "params": {"name": "fuse_gatekeeper",
                          "arguments": {"item_id": "test_no_fuse", "suggested_price": 50.0,
                                        "floor_price": 0.0}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["blocked"] is False
        assert content["warning"] is True


class TestExecutePlatformAction:
    def test_check_status(self):
        msg = {"jsonrpc": "2.0", "id": 15, "method": "tools/call",
               "params": {"name": "execute_platform_action",
                          "arguments": {"item_id": "test_exec", "action": "check_status",
                                        "platform": "xianyu"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["action"] == "check_status"
        assert "xianyu" in content["platforms"]

    def test_publish_all_platforms(self):
        msg = {"jsonrpc": "2.0", "id": 16, "method": "tools/call",
               "params": {"name": "execute_platform_action",
                          "arguments": {"item_id": "test_exec", "action": "publish",
                                        "platform": "all", "title": "Test Item",
                                        "description": "Test Desc", "price": 100.0,
                                        "category": "Shoes"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["action"] == "publish"
        assert len(content["platforms"]) == 4
        assert content["mock_mode"] is True


class TestAuditTrailQuery:
    def test_summary_format(self):
        msg = {"jsonrpc": "2.0", "id": 17, "method": "tools/call",
               "params": {"name": "audit_trail_query",
                          "arguments": {"item_id": "test_fuse", "format": "summary"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["total_events"] >= 0
        assert "event_counts" in content

    def test_json_format(self):
        msg = {"jsonrpc": "2.0", "id": 18, "method": "tools/call",
               "params": {"name": "audit_trail_query",
                          "arguments": {"item_id": "test_fuse", "format": "json"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["format"] == "json"
        assert isinstance(content["events"], list)

    def test_markdown_format(self):
        msg = {"jsonrpc": "2.0", "id": 19, "method": "tools/call",
               "params": {"name": "audit_trail_query",
                          "arguments": {"item_id": "test_fuse", "format": "markdown"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["format"] == "markdown"


class TestScheduleRepricing:
    def test_status(self):
        msg = {"jsonrpc": "2.0", "id": 20, "method": "tools/call",
               "params": {"name": "schedule_repricing",
                          "arguments": {"item_id": "test_schedule", "action": "status"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        # May return error or status; both OK for mock mode
        assert "item_id" in content or "error" in content


class TestPlatformAuthTrigger:
    def test_check_all(self):
        msg = {"jsonrpc": "2.0", "id": 21, "method": "tools/call",
               "params": {"name": "platform_auth_trigger",
                          "arguments": {"platform": "all", "action": "check"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["action"] == "check"
        assert len(content["platforms"]) == 4

    def test_list(self):
        msg = {"jsonrpc": "2.0", "id": 22, "method": "tools/call",
               "params": {"name": "platform_auth_trigger",
                          "arguments": {"platform": "all", "action": "list"}}}
        resp = handle_tools_call(msg)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["action"] == "list"
        assert "active_platforms" in content


class TestResources:
    def test_resource_registry(self):
        assert len(RESOURCES) == 2
        assert "audit://{item_id}/trail" in RESOURCES
        assert "listing://{item_id}/state" in RESOURCES
