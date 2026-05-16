"""Transparency Log — the audit record for AI-assisted decisions.

Appends every pricing decision, price shield interception, publish action,
and delist event to an append-only JSONL file (~/.broker/audit.jsonl).

Design: append-only, line-delimited JSON. Each line is one event.
Never modifies past lines. This is an immutable audit trail.
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

AUDIT_DIR = Path.home() / ".broker"
AUDIT_FILE = AUDIT_DIR / "audit.jsonl"


def _ensure_dir():
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)


def _write_event(event: dict):
    _ensure_dir()
    event["timestamp"] = datetime.now().isoformat()
    with open(AUDIT_FILE, "a") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


# --- Pricing events ---

def log_pricing(item_id: str, recommended_price: float, rationale: str,
                data_point_count: int, sold_count: int, fallback_used: bool = False):
    """Record a pricing research event."""
    _write_event({
        "event_type": "pricing",
        "item_id": item_id,
        "recommended_price": recommended_price,
        "rationale": rationale,
        "data_point_count": data_point_count,
        "sold_count": sold_count,
        "fallback_used": fallback_used,
    })


def log_fuse_check(item_id: str, suggested_price: float, fuse_price: float,
                   blocked: bool, reason: str = ""):
    """Record a price shield check.

    If blocked=True, the AI was prevented from adjusting below the floor.
    This is the key audit event for the pricing safety boundary.
    """
    _write_event({
        "event_type": "fuse_check",
        "item_id": item_id,
        "suggested_price": suggested_price,
        "fuse_price": fuse_price,
        "blocked": blocked,
        "reason": reason,
    })


def log_publish(item_id: str, platform: str, price: float, url: str = "",
                success: bool = True, mock: bool = False):
    """Record a listing publish event."""
    _write_event({
        "event_type": "publish",
        "item_id": item_id,
        "platform": platform,
        "price": price,
        "url": url,
        "success": success,
        "mock_mode": mock,
    })


def log_delist(item_id: str, platform: str, reason: str = "",
               success: bool = True):
    """Record a delist event."""
    _write_event({
        "event_type": "delist",
        "item_id": item_id,
        "platform": platform,
        "reason": reason,
        "success": success,
    })


def log_repricing(item_id: str, old_price: float, new_price: float,
                  fuse_price: float, auto_executed: bool = True):
    """Record an automatic repricing event."""
    _write_event({
        "event_type": "repricing",
        "item_id": item_id,
        "old_price": old_price,
        "new_price": new_price,
        "fuse_price": fuse_price,
        "auto_executed": auto_executed,
        "above_fuse": new_price >= fuse_price if fuse_price else True,
    })


def log_schedule_registered(item_id: str, interval_days: int,
                            next_date: str):
    """Record schedule registration."""
    _write_event({
        "event_type": "schedule_registered",
        "item_id": item_id,
        "interval_days": interval_days,
        "next_repricing_date": next_date,
    })


# --- Audit retrieval ---

def get_audit_trail(item_id: str) -> list[dict]:
    """Retrieve the complete audit trail for an item (immutable history)."""
    _ensure_dir()
    if not AUDIT_FILE.exists():
        return []
    trail = []
    with open(AUDIT_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
                if event.get("item_id") == item_id:
                    trail.append(event)
            except json.JSONDecodeError:
                continue
    return trail


def get_recent_events(event_type: Optional[str] = None, limit: int = 50) -> list[dict]:
    """Get recent audit events, optionally filtered by type."""
    _ensure_dir()
    if not AUDIT_FILE.exists():
        return []
    events = []
    with open(AUDIT_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
                if event_type is None or event.get("event_type") == event_type:
                    events.append(event)
            except json.JSONDecodeError:
                continue
    return events[-limit:]


def format_trail(item_id: str) -> str:
    """Format the audit trail as a human-readable timeline."""
    trail = get_audit_trail(item_id)
    if not trail:
        return f"No audit events found for {item_id}."

    lines = [
        f"## Transparency Log — {item_id}",
        "",
        "| Time | Event | Details |",
        "|------|-------|---------|",
    ]
    for event in trail:
        ts = event["timestamp"][:19]
        etype = event["event_type"]
        if etype == "pricing":
            detail = f"Rec ¥{event['recommended_price']:,.2f} ({event['data_point_count']} pts, {event['sold_count']} sold)"
        elif etype == "fuse_check":
            icon = "⛔ BLOCKED" if event["blocked"] else "✅ SAFE"
            detail = f"{icon} ¥{event['suggested_price']:,.2f} vs fuse ¥{event['fuse_price']:,.2f}"
        elif etype == "publish":
            mock = " [MOCK]" if event.get("mock_mode") else ""
            detail = f"{event['platform']} ¥{event['price']:,.2f}{mock}"
        elif etype == "delist":
            detail = f"{event['platform']}: {event['reason']}"
        elif etype == "repricing":
            detail = f"¥{event['old_price']:,.2f} → ¥{event['new_price']:,.2f} (fuse: ¥{event['fuse_price']:,.2f})"
        elif etype == "schedule_registered":
            detail = f"Every {event['interval_days']}d, next: {event['next_repricing_date']}"
        else:
            detail = json.dumps(event, ensure_ascii=False)[:100]
        lines.append(f"| {ts} | {etype} | {detail} |")

    return "\n".join(lines)
