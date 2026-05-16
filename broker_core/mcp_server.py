#!/usr/bin/env python3
"""MCP Server — SkillHub Multi-Platform Smart Resale Agent.

Implements the Model Context Protocol (JSON-RPC 2.0 over stdio).
Exposes 7 MCP tools that wrap the broker_core engine.

Usage:
    python3 mcp_server.py              # stdio mode (Claude Desktop / Code)
    python3 mcp_server.py --sse 8765   # SSE mode (web frontends, future)

Protocol spec: https://modelcontextprotocol.io/docs/concepts/architecture
"""

import inspect
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Optional

# Ensure broker_core is importable from any working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def _read_api_key() -> Optional[str]:
    """Read Anthropic API key from env var, ~/.broker/api_key file, or MCP env."""
    # 1. Environment variable
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if key and key.startswith("sk-ant-"):
        return key

    # 2. ~/.broker/api_key file (simplest for users — one-time setup)
    key_file = Path.home() / ".broker" / "api_key"
    if key_file.exists():
        key = key_file.read_text().strip()
        if key.startswith("sk-ant-"):
            return key

    return None


# ── Tool registry ────────────────────────────────────────────────────────────
TOOLS = {}
RESOURCES = {}

def tool(name: str, description: str, parameters: dict):
    """Decorator: register a function as an MCP tool."""
    def decorator(func):
        sig = inspect.signature(func)
        required = [
            p_name for p_name, p in sig.parameters.items()
            if p.default is inspect.Parameter.empty
        ]
        TOOLS[name] = {
            "name": name,
            "description": description,
            "inputSchema": {
                "type": "object",
                "properties": parameters,
                "required": required,
            },
            "handler": func,
        }
        return func
    return decorator


def resource(uri_pattern: str, description: str):
    """Decorator: register a function as an MCP resource."""
    def decorator(func):
        RESOURCES[uri_pattern] = {
            "uri": uri_pattern,
            "description": description,
            "handler": func,
        }
        return func
    return decorator


# ═══════════════════════════════════════════════════════════════════════════════
# MCP Tools — 7 tools wrapping the broker_core engine
# ═══════════════════════════════════════════════════════════════════════════════

@tool(
    name="cognitive_intake",
    description="Step 1: Analyze a product photo and extract structured product information. "
                "MUST be called FIRST in any resale workflow. "
                "Uses the Anthropic Vision API to identify brand, model, condition, material, flaws, etc. "
                "Returns a ProductInfo dict. Requires ANTHROPIC_API_KEY in environment.",
    parameters={
        "image_base64": {"type": "string", "description": "Base64-encoded image data"},
        "image_url": {"type": "string", "description": "URL of the product image (alternative to base64)"},
    }
)
def cognitive_intake(image_base64: str = "", image_url: str = "") -> dict:
    """Photo → structured product info."""
    from broker_core.platform_client import is_mock_mode

    if is_mock_mode():
        return {
            "brand": "Nike", "product_name": "Air Max 270", "model": "React",
            "category_path": "Shoes > Athletic", "condition_grade": "B",
            "condition_detail": "Minor scuffs on heel, otherwise excellent",
            "material": "Mesh/Leather", "color": "Black/White", "size": "US 10",
            "notable_features": ["Air Max cushioning", "React foam", "Reflective accents"],
            "flaws": ["Minor heel scuffs"], "estimated_original_retail": "$150–$180",
            "confidence_notes": "Mock mode — set BROKER_MOCK_MODE=false for real API",
            "mock_mode": True,
        }

    api_key = _read_api_key()
    if not api_key:
        return {"error": "ANTHROPIC_API_KEY not found. Set it via one of:\n"
                         "  1. export ANTHROPIC_API_KEY='sk-ant-...'\n"
                         "  2. echo 'sk-ant-...' > ~/.broker/api_key\n"
                         "  3. Set in claude_desktop_config.json env section"}

    # Real API call
    import base64
    from anthropic import Anthropic

    if image_url and not image_base64:
        import requests as req
        resp = req.get(image_url, timeout=30)
        resp.raise_for_status()
        image_base64 = base64.b64encode(resp.content).decode()
        media_type = resp.headers.get("content-type", "image/jpeg")
    elif image_base64:
        media_type = "image/jpeg"
    else:
        return {"error": "Provide image_base64 or image_url"}

    import importlib.util
    recognize_path = Path(__file__).resolve().parent.parent / "skills" / "broker-recognize" / "scripts" / "recognize.py"
    spec = importlib.util.spec_from_file_location("recognize", recognize_path)
    recognize = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recognize)
    ANALYSIS_PROMPT = recognize.ANALYSIS_PROMPT
    parse_response = recognize.parse_response
    ProductInfo = recognize.ProductInfo

    client = Anthropic(api_key=api_key)
    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": image_base64}},
            {"type": "text", "text": ANALYSIS_PROMPT},
        ]}]
    )
    product = parse_response(resp.content[0].text)
    from dataclasses import asdict
    result = asdict(product)
    result["mock_mode"] = False
    return result


@tool(
    name="generate_xai_pricing",
    description="Step 2: Search authorized platforms for comparable listings and generate a "
                "transparency price report. Returns recommended price, median sold/active prices, "
                "market sentiment, and full rationale. MUST be called after cognitive_intake.",
    parameters={
        "brand": {"type": "string", "description": "Product brand"},
        "product_name": {"type": "string", "description": "Product name"},
        "model": {"type": "string", "description": "Model number or name (optional)"},
        "condition_grade": {"type": "string", "description": "Condition grade A-E"},
    }
)
def generate_xai_pricing(brand: str, product_name: str, model: str = "", condition_grade: str = "B") -> dict:
    """Price research across all bound platforms."""
    from broker_core.platform_client import search_all_platforms, is_mock_mode
    from broker_core import audit_logger
    import statistics

    query = f"{brand} {product_name} {model}".strip()
    results = search_all_platforms(query)
    mock = is_mock_mode()

    sold = [r for r in results if r.is_sold]
    active = [r for r in results if not r.is_sold]
    all_prices = [r.price for r in results if r.price > 0]

    report = {
        "product_summary": query,
        "platforms_searched": list(set(r.platform for r in results)),
        "data_point_count": len(results),
        "sold_count": len(sold),
        "mock_mode": mock,
    }

    if all_prices:
        report["price_range_low"] = round(min(all_prices), 2)
        report["price_range_high"] = round(max(all_prices), 2)

    if active:
        active_prices = [r.price for r in active if r.price > 0]
        report["median_active_price"] = round(statistics.median(active_prices), 2)

    if sold:
        sold_prices = [r.price for r in sold if r.price > 0]
        report["median_sold_price"] = round(statistics.median(sold_prices), 2)
        report["recommended_price"] = report["median_sold_price"]
        report["rationale"] = f"Median of {len(sold)} actually-sold comparable items"
    elif active:
        report["recommended_price"] = round(report["median_active_price"] * 0.95, 2)
        report["rationale"] = "5% below active median for competitiveness (no sold data)"
    else:
        report["recommended_price"] = 0
        report["rationale"] = "Insufficient data"

    # Market sentiment
    if sold and active:
        ratio = len(sold) / len(active)
        if ratio > 1.5:
            report["market_sentiment"] = "seller_favorable"
        elif ratio < 0.5:
            report["market_sentiment"] = "buyer_favorable"
        else:
            report["market_sentiment"] = "balanced"

    # Sample data points
    report["sample_data_points"] = [
        {"platform": r.platform, "price": r.price, "is_sold": r.is_sold}
        for r in results[:10]
    ]

    # Log to audit trail (same as the scheduler check script does)
    audit_logger.log_pricing(
        item_id="pricing_" + query.replace(" ", "_"),
        recommended_price=report.get("recommended_price", 0),
        rationale=report.get("rationale", ""),
        data_point_count=len(results),
        sold_count=len(sold),
    )

    return report


@tool(
    name="fuse_gatekeeper",
    description="Step 3 — MANDATORY GATE: Validate a suggested price against the hard-stop Price Shield "
                "(unbreachable floor price). Returns {{blocked: true/false, reason: str}}. "
                "If blocked==true, ALL downstream publish/repricing actions MUST be cancelled. "
                "This is the pricing safety boundary. Every check is logged to the immutable audit trail.",
    parameters={
        "item_id": {"type": "string", "description": "Listing item ID"},
        "suggested_price": {"type": "number", "description": "The price being proposed"},
        "floor_price": {"type": "number", "description": "The fuse floor price. If 0, reads from listing state."},
    }
)
def fuse_gatekeeper(item_id: str, suggested_price: float, floor_price: float = 0.0) -> dict:
    """Fuse check — the hard-stop price floor validator."""
    from broker_core import audit_logger

    # If floor not provided, try to read from listing state
    if floor_price <= 0:
        from broker_core.state_manager import ListingsStore
        store = ListingsStore()
        listing = store.get(item_id)
        if listing:
            floor_price = listing.fuse_price

    if floor_price <= 0:
        # No fuse set — warn but don't block
        audit_logger.log_fuse_check(item_id, suggested_price, 0.0, blocked=False,
                                    reason="No fuse set — allowing with warning")
        return {
            "blocked": False,
            "suggested_price": suggested_price,
            "floor_price": 0.0,
            "reason": "No fuse set. Consider setting one via broker-fuse for asset protection.",
            "warning": True,
        }

    blocked = suggested_price < floor_price
    reason = (
        f"FUSE BREACH: ¥{suggested_price} < floor ¥{floor_price}. Asset protection triggered."
        if blocked
        else f"Price ¥{suggested_price} >= floor ¥{floor_price}. Safe."
    )

    audit_logger.log_fuse_check(item_id, suggested_price, floor_price,
                                blocked=blocked, reason=reason)

    return {
        "blocked": blocked,
        "suggested_price": suggested_price,
        "floor_price": floor_price,
        "reason": reason,
    }


@tool(
    name="execute_platform_action",
    description="Step 4: Execute actions on bound platforms (publish, delist, repricing, check_status). "
                "PRECONDITION: fuse_gatekeeper MUST have returned {{blocked: false}} before calling with "
                "action=publish or action=repricing. "
                "Publish requires user confirmation before calling. Delist auto-executes.",
    parameters={
        "item_id": {"type": "string", "description": "Listing item ID"},
        "action": {"type": "string", "description": "publish | delist | repricing | check_status"},
        "platform": {"type": "string", "description": "Target platform: xianyu, zhuanzhuan, ebay, depop, or 'all'"},
        "title": {"type": "string", "description": "Listing title (required for publish)"},
        "description": {"type": "string", "description": "Listing description (for publish)"},
        "price": {"type": "number", "description": "Listing price (for publish/repricing)"},
        "category": {"type": "string", "description": "Platform category (for publish)"},
    }
)
def execute_platform_action(item_id: str, action: str, platform: str = "all",
                            title: str = "", description: str = "",
                            price: float = 0.0, category: str = "") -> dict:
    """Execute actions on platforms using stored sessions."""
    from broker_core.platform_client import get_client, ListingDraft, is_mock_mode
    from broker_core import audit_logger

    platforms = [platform] if platform != "all" else ["xianyu", "zhuanzhuan", "ebay", "depop"]
    results = {}
    mock = is_mock_mode()

    for plat in platforms:
        client = get_client(plat)
        if client is None:
            results[plat] = {"success": False, "error": "No session. Run platform_auth_trigger first."}
            continue

        try:
            if action == "publish":
                draft = ListingDraft(
                    title=title, description=description, price=price, category=category,
                )
                url = client.publish(draft)
                results[plat] = {"success": url is not None, "listing_url": url or ""}
                audit_logger.log_publish(item_id, plat, price, url or "", success=url is not None, mock=mock)

            elif action == "delist":
                # Get stored URL from state
                from broker_core.state_manager import ListingsStore
                store = ListingsStore()
                listing = store.get(item_id)
                url = listing.platform_urls.get(plat, "") if listing else ""
                ok = client.delist(url) if url else True
                results[plat] = {"success": ok, "action": "delist"}
                audit_logger.log_delist(item_id, plat, reason=f"Delist via {action}", success=ok)

            elif action == "check_status":
                from broker_core.state_manager import ListingsStore
                store = ListingsStore()
                listing = store.get(item_id)
                url = listing.platform_urls.get(plat, "") if listing else ""
                status = client.check_listing_status(url) if url else "not_found"
                results[plat] = {"status": status, "listing_url": url}

            elif action == "repricing":
                results[plat] = {"success": True, "action": "repricing", "new_price": price}
                audit_logger.log_repricing(item_id, 0, price, 0, auto_executed=False)

        except Exception as e:
            results[plat] = {"success": False, "error": str(e)}

    all_ok = all(r.get("success", True) for r in results.values())
    return {"action": action, "platforms": results, "success": all_ok, "mock_mode": mock}


@tool(
    name="audit_trail_query",
    description="Query the immutable Transparency Log for a listing. Returns all recorded events: "
                "pricing research, shield checks, publishes, repricing, delists, and schedule registrations. "
                "Call after every decision to maintain full transparency.",
    parameters={
        "item_id": {"type": "string", "description": "Listing item ID to query"},
        "format": {"type": "string", "description": "Output format: json, markdown, or summary"},
    }
)
def audit_trail_query(item_id: str, format: str = "json"):
    """Retrieve the immutable audit trail."""
    from broker_core import audit_logger

    if format == "markdown":
        return {"format": "markdown", "content": audit_logger.format_trail(item_id)}
    elif format == "summary":
        trail = audit_logger.get_audit_trail(item_id)
        event_counts = {}
        for e in trail:
            t = e["event_type"]
            event_counts[t] = event_counts.get(t, 0) + 1
        return {
            "item_id": item_id,
            "total_events": len(trail),
            "event_counts": event_counts,
            "last_event": trail[-1]["event_type"] if trail else "none",
        }
    else:
        return {"format": "json", "events": audit_logger.get_audit_trail(item_id)}


@tool(
    name="schedule_repricing",
    description="Step 5: Register/unregister the system-level scheduler (launchd on macOS, cron on Linux) "
                "for automatic daily repricing checks. Auto-executed after successful publish. "
                "The scheduler will never price below the fuse floor.",
    parameters={
        "item_id": {"type": "string", "description": "Listing item ID"},
        "interval_days": {"type": "integer", "description": "Days between repricing checks (default 7)"},
        "action": {"type": "string", "description": "register | unregister | status"},
    }
)
def schedule_repricing(item_id: str, interval_days: int = 7, action: str = "register") -> dict:
    """Manage the repricing schedule."""
    from broker_core import scheduler, audit_logger
    from broker_core.state_manager import ListingsStore
    from datetime import date

    store = ListingsStore()
    listing = store.get(item_id)

    if action == "register":
        ok = scheduler.register()
        if listing:
            listing.repricing_interval_days = interval_days
            next_date = date.today()
            # Use simple day arithmetic since timedelta with replace is fragile across months
            from datetime import timedelta
            listing.next_repricing_date = (next_date + timedelta(days=interval_days)).isoformat()
            store.update(listing)
        audit_logger.log_schedule_registered(item_id, interval_days, listing.next_repricing_date if listing else "")
        return {
            "success": ok,
            "interval_days": interval_days,
            "next_repricing_date": listing.next_repricing_date if listing else "",
            "os": "macOS (launchd)" if scheduler._is_macos() else "Linux (cron)",
        }

    elif action == "unregister":
        ok = scheduler.unregister()
        return {"success": ok, "action": "unregister"}

    elif action == "status":
        if listing:
            return {
                "item_id": item_id,
                "interval_days": listing.repricing_interval_days,
                "next_repricing_date": listing.next_repricing_date,
                "last_repriced_date": listing.last_repriced_date,
                "fuse_price": listing.fuse_price,
                "current_price": listing.current_price,
                "status": listing.status,
            }
        return {"error": f"Listing {item_id} not found"}


@tool(
    name="platform_auth_trigger",
    description="Pre-step: Bind or verify platform account sessions. Opens a browser for the user "
                "to log in once, then persists cookies to ~/.broker/sessions/. "
                "Sessions last ~30 days. Call before any search/publish action.",
    parameters={
        "platform": {"type": "string", "description": "xianyu | zhuanzhuan | ebay | depop | all"},
        "action": {"type": "string", "description": "login | check | logout | list"},
    }
)
def platform_auth_trigger(platform: str = "all", action: str = "check") -> dict:
    """Manage platform authentication."""
    from broker_core import session_manager

    platforms = [platform] if platform != "all" else list(session_manager.PLATFORM_LOGIN_URLS.keys())

    if action == "login":
        results = {}
        for plat in platforms:
            try:
                session = session_manager.login(plat)
                ok = session is not None
                results[plat] = {"success": ok, "message": f"Login {'OK' if ok else 'failed'}"}
            except Exception as e:
                results[plat] = {"success": False, "error": str(e)}
        return {"action": "login", "platforms": results}

    elif action == "check":
        results = {}
        for plat in platforms:
            active = session_manager.check_session_active(plat)
            results[plat] = {"active": active}
        return {"action": "check", "platforms": results}

    elif action == "logout":
        results = {}
        for plat in platforms:
            session_manager.remove_session(plat)
            results[plat] = {"logged_out": True}
        return {"action": "logout", "platforms": results}

    elif action == "list":
        active = session_manager.active_platforms()
        return {"action": "list", "active_platforms": active,
                "all_platforms": list(session_manager.PLATFORM_LOGIN_URLS.keys())}


# ═══════════════════════════════════════════════════════════════════════════════
# MCP Resources — read-only data
# ═══════════════════════════════════════════════════════════════════════════════

@resource(
    uri_pattern="audit://{item_id}/trail",
    description="Immutable audit trail for a specific listing item"
)
def get_audit_resource(item_id: str) -> str:
    from broker_core import audit_logger
    return audit_logger.format_trail(item_id)


@resource(
    uri_pattern="listing://{item_id}/state",
    description="Current state of a listing"
)
def get_listing_state(item_id: str) -> dict:
    from broker_core.state_manager import ListingsStore
    from dataclasses import asdict
    store = ListingsStore()
    listing = store.get(item_id)
    return asdict(listing) if listing else {"error": "not_found"}


# ═══════════════════════════════════════════════════════════════════════════════
# MCP Protocol Implementation (JSON-RPC 2.0 over stdio)
# ═══════════════════════════════════════════════════════════════════════════════

SERVER_NAME = "skillhub-mcp-server"
SERVER_VERSION = "2.0.0"


def _send(response: dict):
    """Write a JSON-RPC response to stdout (line-delimited JSON)."""
    sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _error(id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": message}}


def handle_initialize(msg: dict) -> dict:
    """Handle the MCP initialize request."""
    return {
        "jsonrpc": "2.0",
        "id": msg["id"],
        "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {
                "tools": {},
                "resources": {},
            },
            "serverInfo": {
                "name": SERVER_NAME,
                "version": SERVER_VERSION,
            },
        },
    }


def handle_tools_list(msg: dict) -> dict:
    """Handle tools/list — return all registered MCP tools."""
    tools = []
    for name, t in TOOLS.items():
        tools.append({
            "name": t["name"],
            "description": t["description"],
            "inputSchema": t["inputSchema"],
        })
    return {"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": tools}}


def handle_tools_call(msg: dict) -> dict:
    """Handle tools/call — invoke a registered MCP tool."""
    params = msg.get("params", {})
    tool_name = params.get("name", "")
    arguments = params.get("arguments", {})

    tool_entry = TOOLS.get(tool_name)
    if tool_entry is None:
        return _error(msg["id"], -32601, f"Tool not found: {tool_name}")

    try:
        handler = tool_entry["handler"]
        result = handler(**arguments)
        # Convert result to MCP content format
        text = json.dumps(result, ensure_ascii=False, default=str) if isinstance(result, dict) else str(result)
        return {
            "jsonrpc": "2.0",
            "id": msg["id"],
            "result": {
                "content": [{"type": "text", "text": text}],
            },
        }
    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": msg["id"],
            "result": {
                "content": [{"type": "text", "text": json.dumps({
                    "error": str(e),
                    "traceback": traceback.format_exc(),
                }, ensure_ascii=False)}],
                "isError": True,
            },
        }


def handle_resources_list(msg: dict) -> dict:
    """Handle resources/list — return registered resource URIs."""
    resources = []
    for uri, r in RESOURCES.items():
        resources.append({"uri": uri, "description": r["description"]})
    return {"jsonrpc": "2.0", "id": msg["id"], "result": {"resources": resources}}


def handle_resources_read(msg: dict) -> dict:
    """Handle resources/read — serve a resource by URI."""
    uri = msg.get("params", {}).get("uri", "")
    # Simple URI matching: audit://{id}/trail or listing://{id}/state
    for pattern, r in RESOURCES.items():
        # Convert pattern to simple match
        prefix = pattern.split("{")[0]
        if uri.startswith(prefix):
            # Extract {item_id} from URI
            rest = uri[len(prefix):]
            item_id = rest.split("/")[0] if "/" in rest else rest
            try:
                result = r["handler"](item_id=item_id)
                text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
                return {
                    "jsonrpc": "2.0",
                    "id": msg["id"],
                    "result": {"contents": [{"uri": uri, "text": text}]},
                }
            except Exception as e:
                return _error(msg["id"], -32000, str(e))

    return _error(msg["id"], -32000, f"Resource not found: {uri}")


# Method routing
METHODS = {
    "initialize": handle_initialize,
    "initialized": lambda msg: None,  # notification, no response
    "tools/list": handle_tools_list,
    "tools/call": handle_tools_call,
    "resources/list": handle_resources_list,
    "resources/read": handle_resources_read,
}


def serve_stdio():
    """Run the MCP server in stdio mode (JSON-RPC line-delimited)."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        method = msg.get("method", "")
        handler = METHODS.get(method)

        if handler is None:
            _send(_error(msg.get("id"), -32601, f"Method not found: {method}"))
            continue

        result = handler(msg)
        if result is not None:
            _send(result)


# ═══════════════════════════════════════════════════════════════════════════════
# Entry Point
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    import argparse
    p = argparse.ArgumentParser(description="SkillHub MCP Server")
    p.add_argument("--sse", type=int, default=0, help="Run in SSE mode on the given port")
    args = p.parse_args()

    if args.sse:
        print(f"MCP SSE mode on port {args.sse} — coming soon")
        serve_stdio()
    else:
        serve_stdio()


if __name__ == "__main__":
    main()
