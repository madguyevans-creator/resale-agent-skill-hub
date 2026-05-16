"""State manager: persistent tracking of all listings across their lifecycle.

Uses ~/.broker/listings.json as the single source of truth.
"""

import json
import os
import uuid
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Optional

STATE_DIR = Path.home() / ".broker"
STATE_FILE = STATE_DIR / "listings.json"


@dataclass
class ListingState:
    """Complete state for one listing."""
    item_id: str
    product_brand: str
    product_name: str
    product_model: str
    product_category: str
    product_condition_grade: str
    product_condition_detail: str
    product_color: str
    product_material: str

    # Pricing
    recommended_price: float
    current_price: float
    fuse_price: float = 0.0
    currency: str = "CNY"

    # Schedule
    repricing_interval_days: int = 7
    next_repricing_date: str = ""
    last_repriced_date: str = ""
    repricing_history: list[dict] = field(default_factory=list)

    # Platform state
    platforms: list[str] = field(default_factory=list)
    platform_urls: dict[str, str] = field(default_factory=dict)  # platform → listing_url
    status: str = "drafting"  # drafting, listed, sold, cancelled

    # Timestamps
    created_date: str = ""
    listed_date: str = ""
    sold_date: str = ""

    product_image_paths: list[str] = field(default_factory=list)


class ListingsStore:
    """Persistent store for all listing states."""

    def __init__(self):
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self._ensure_file()

    def _ensure_file(self):
        if not STATE_FILE.exists():
            STATE_FILE.write_text(json.dumps({"listings": {}, "updated_at": ""}))

    def _read(self) -> dict:
        try:
            return json.loads(STATE_FILE.read_text())
        except (json.JSONDecodeError, FileNotFoundError):
            return {"listings": {}, "updated_at": ""}

    def _write(self, data: dict):
        data["updated_at"] = datetime.now().isoformat()
        STATE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False))

    def create(self, state: ListingState) -> str:
        """Create a new listing. Returns item_id."""
        if not state.item_id:
            state.item_id = f"broker_{uuid.uuid4().hex[:8]}"
        if not state.created_date:
            state.created_date = date.today().isoformat()

        data = self._read()
        data["listings"][state.item_id] = asdict(state)
        self._write(data)
        return state.item_id

    def get(self, item_id: str) -> Optional[ListingState]:
        data = self._read()
        raw = data["listings"].get(item_id)
        if raw is None:
            return None
        return ListingState(**raw)

    def update(self, state: ListingState):
        data = self._read()
        data["listings"][state.item_id] = asdict(state)
        self._write(data)

    def delete(self, item_id: str):
        data = self._read()
        data["listings"].pop(item_id, None)
        self._write(data)

    def list_active(self) -> list[ListingState]:
        """Return all active (listed) items."""
        data = self._read()
        return [
            ListingState(**raw)
            for raw in data["listings"].values()
            if raw.get("status") == "listed"
        ]

    def list_due_repricing(self) -> list[ListingState]:
        """Return active listings that are due for repricing today."""
        today = date.today().isoformat()
        active = self.list_active()
        return [
            s for s in active
            if s.next_repricing_date and s.next_repricing_date <= today
        ]

    def mark_sold(self, item_id: str):
        """Mark a listing as sold."""
        state = self.get(item_id)
        if state:
            state.status = "sold"
            state.sold_date = date.today().isoformat()
            self.update(state)
