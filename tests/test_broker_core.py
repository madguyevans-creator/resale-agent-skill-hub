"""Tests for broker-core shared engine."""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))
from broker_core.state_manager import ListingsStore, ListingState, STATE_DIR
from broker_core.platform_client import (
    PriceResult, ListingDraft, get_client,
    PLATFORM_CLIENTS, XianyuClient, ZhuanzhuanClient,
    EbayClient, DepopClient,
)


class TestListingsStore:
    def test_create_and_get(self):
        store = ListingsStore()
        state = ListingState(
            item_id="test_001",
            product_brand="Nike", product_name="Air Max",
            product_model="", product_category="Shoes",
            product_condition_grade="B", product_condition_detail="Light wear",
            product_color="White", product_material="Leather",
            recommended_price=300, current_price=288,
        )
        item_id = store.create(state)
        assert item_id == "test_001"

        retrieved = store.get("test_001")
        assert retrieved is not None
        assert retrieved.product_brand == "Nike"
        assert retrieved.current_price == 288

    def test_auto_generates_id(self):
        store = ListingsStore()
        state = ListingState(
            item_id="",
            product_brand="Apple", product_name="iPhone",
            product_model="", product_category="Electronics",
            product_condition_grade="A", product_condition_detail="Mint",
            product_color="Black", product_material="",
            recommended_price=3500, current_price=3500,
        )
        item_id = store.create(state)
        assert item_id.startswith("broker_")
        assert len(item_id) > 8

    def test_update(self):
        store = ListingsStore()
        state = ListingState(
            item_id="test_002",
            product_brand="Sony", product_name="WH-1000XM4",
            product_model="", product_category="Electronics > Audio",
            product_condition_grade="B", product_condition_detail="Minor scratches",
            product_color="Black", product_material="",
            recommended_price=800, current_price=780,
        )
        store.create(state)
        state.current_price = 750
        store.update(state)
        assert store.get("test_002").current_price == 750

    def test_list_active(self):
        store = ListingsStore()
        s1 = store.create(ListingState(
            item_id="act_1", product_brand="A", product_name="a",
            product_model="", product_category="", product_condition_grade="B",
            product_condition_detail="", product_color="", product_material="",
            recommended_price=100, current_price=100, status="listed",
        ))
        s2 = store.create(ListingState(
            item_id="act_2", product_brand="B", product_name="b",
            product_model="", product_category="", product_condition_grade="C",
            product_condition_detail="", product_color="", product_material="",
            recommended_price=200, current_price=200, status="drafting",
        ))
        active = store.list_active()
        assert len(active) >= 1
        assert all(s.status == "listed" for s in active)

    def test_mark_sold(self):
        store = ListingsStore()
        store.create(ListingState(
            item_id="sold_test", product_brand="X", product_name="x",
            product_model="", product_category="", product_condition_grade="A",
            product_condition_detail="", product_color="", product_material="",
            recommended_price=50, current_price=50, status="listed",
        ))
        store.mark_sold("sold_test")
        s = store.get("sold_test")
        assert s.status == "sold"
        assert s.sold_date

    def test_delete(self):
        store = ListingsStore()
        store.create(ListingState(
            item_id="del_test", product_brand="D", product_name="d",
            product_model="", product_category="", product_condition_grade="B",
            product_condition_detail="", product_color="", product_material="",
            recommended_price=10, current_price=10,
        ))
        store.delete("del_test")
        assert store.get("del_test") is None


class TestPriceResult:
    def test_dataclass(self):
        pr = PriceResult(platform="xianyu", title="Test", price=100)
        assert pr.currency == "CNY"
        assert pr.is_sold is False
        assert pr.url == ""


class TestListingDraft:
    def test_dataclass(self):
        draft = ListingDraft(
            title="Test Listing", description="A test",
            price=99, category="Test > Items",
            tags=["test", "sample"], condition_grade="B",
        )
        assert draft.title == "Test Listing"
        assert draft.images == []


class TestPlatformClients:
    def test_registry_has_all_platforms(self):
        assert set(PLATFORM_CLIENTS.keys()) == {"xianyu", "zhuanzhuan", "ebay", "depop"}

    def test_get_client_without_session(self):
        # No session stored: in mock mode returns a client, in real mode returns None
        import os
        client = get_client("xianyu")
        if os.environ.get("BROKER_MOCK_MODE", "true").lower() == "true":
            # Mock mode: client is returned with a dummy session
            assert client is not None
            assert client.mock_mode is True
        else:
            assert client is None


class TestSessionManager:
    def test_import(self):
        from broker_core import session_manager
        assert hasattr(session_manager, 'get_session')
        assert hasattr(session_manager, 'login')
        assert hasattr(session_manager, 'check_session_active')
        assert hasattr(session_manager, 'active_platforms')


class TestScheduler:
    def test_import(self):
        from broker_core import scheduler
        assert hasattr(scheduler, 'register')
        assert hasattr(scheduler, 'unregister')
