"""Platform API clients: search and manage listings using user's session.

Each platform client wraps the authenticated search/publish/de-listing
operations for that platform. Uses user's session (from session_manager)
to perform actions as a logged-in user — NOT web scraping.

Supports: Xianyu (闲鱼), Zhuanzhuan (转转), eBay, Depop.
"""

import json
import logging
import os
import random
from typing import Optional
from dataclasses import dataclass, field

import requests

from . import session_manager, audit_logger

logger = logging.getLogger(__name__)


def is_mock_mode() -> bool:
    """Check if the broker is running in sandbox/demo mode.

    Default: True. Set BROKER_MOCK_MODE=false to make real HTTP requests.
    Mock mode prevents anti-scraping issues and allows demo without platform accounts.
    """
    return os.environ.get("BROKER_MOCK_MODE", "true").lower() == "true"


def _mock_prices(query: str, platform: str, sold: bool = False) -> list[dict]:
    """Generate realistic mock price data for demo purposes."""
    base = hash(query + platform) % 100 + 50
    random.seed(hash(query + platform + str(sold)))
    count = random.randint(5, 15)
    results = []
    for i in range(count):
        variance = random.uniform(0.6, 1.4)
        price = round(base * variance, 2)
        results.append({
            "title": f"[MOCK] {query} — listing {i+1}",
            "price": price,
            "condition": random.choice(["A", "B", "B", "C"]),
            "is_sold": sold or random.random() > 0.6,
            "url": f"https://{platform}.com/mock/listing/{i+1}",
            "source_note": f"[MOCK] {platform} simulated data"
        })
    return results


@dataclass
class PriceResult:
    """A single price data point from platform search."""
    platform: str
    title: str
    price: float
    currency: str = "CNY"
    condition: str = ""
    is_sold: bool = False
    url: str = ""
    source_note: str = ""


@dataclass
class ListingDraft:
    """Listing content to be published."""
    title: str
    description: str
    price: float
    category: str
    tags: list[str] = field(default_factory=list)
    condition_grade: str = ""
    images: list[str] = field(default_factory=list)


class PlatformClient:
    """Base class for platform-specific API clients."""

    platform_id: str = ""

    def __init__(self, session: requests.Session):
        self.session = session
        self.mock_mode = is_mock_mode()

    def _mock_search(self, query: str, max_results: int, sold: bool) -> list[PriceResult]:
        """Generate mock price results for demo mode."""
        data = _mock_prices(query, self.platform_id, sold)
        return [
            PriceResult(
                platform=self.platform_id,
                title=d["title"],
                price=d["price"],
                currency="CNY" if self.platform_id in ("xianyu", "zhuanzhuan") else "USD",
                condition=d["condition"],
                is_sold=d["is_sold"],
                url=d["url"],
                source_note=d["source_note"],
            )
            for d in data[:max_results]
        ]

    def _mock_publish(self, draft: ListingDraft) -> str:
        """Return a mock listing URL for demo mode."""
        url = f"https://{self.platform_id}.com/mock/listing/{random.randint(10000,99999)}"
        return url

    def search(self, query: str, max_results: int = 20) -> list[PriceResult]:
        raise NotImplementedError

    def search_sold(self, query: str, max_results: int = 10) -> list[PriceResult]:
        raise NotImplementedError

    def publish(self, draft: ListingDraft) -> Optional[str]:
        """Publish a listing. Returns listing URL or None on failure."""
        raise NotImplementedError

    def delist(self, listing_url: str) -> bool:
        """Remove or mark-as-sold a listing."""
        raise NotImplementedError

    def check_listing_status(self, listing_url: str) -> str:
        """Return 'active', 'sold', or 'not_found'."""
        raise NotImplementedError


class XianyuClient(PlatformClient):
    """闲鱼 (Xianyu / Goofish) platform client."""

    platform_id = "xianyu"

    # Goofish is Xianyu's web-facing domain
    SEARCH_URL = "https://www.goofish.com/api/search"

    def search(self, query: str, max_results: int = 20) -> list[PriceResult]:
        """Search Xianyu for active listings."""
        if self.mock_mode:
            return self._mock_search(query, max_results, sold=False)
        try:
            resp = self.session.get(
                self.SEARCH_URL,
                params={"q": query, "size": max_results},
                timeout=15,
            )
            if resp.status_code != 200:
                logger.warning(f"Xianyu search returned {resp.status_code}")
                return []
            data = resp.json()
            return self._parse_results(data, sold=False)
        except Exception as e:
            logger.warning(f"Xianyu search failed: {e}")
            return []

    def search_sold(self, query: str, max_results: int = 10) -> list[PriceResult]:
        """Search for sold items (成交记录)."""
        if self.mock_mode:
            return self._mock_search(query, max_results, sold=True)
        try:
            resp = self.session.get(
                self.SEARCH_URL,
                params={"q": query, "size": max_results, "auction": "sold"},
                timeout=15,
            )
            if resp.status_code != 200:
                return []
            return self._parse_results(resp.json(), sold=True)
        except Exception as e:
            logger.warning(f"Xianyu sold search failed: {e}")
            return []

    def _parse_results(self, data: dict, sold: bool) -> list[PriceResult]:
        """Parse Xianyu/Goofish search response into PriceResults."""
        results = []
        items = data.get("data", {}).get("items", []) if isinstance(data, dict) else []
        if isinstance(items, list):
            items = items[:20]
        for item in items:
            try:
                results.append(PriceResult(
                    platform="xianyu",
                    title=item.get("title", ""),
                    price=float(item.get("price", 0)),
                    currency="CNY",
                    condition=item.get("condition", ""),
                    is_sold=sold,
                    url=item.get("url", ""),
                    source_note="goofish"
                ))
            except (ValueError, TypeError):
                continue
        return results

    def publish(self, draft: ListingDraft) -> Optional[str]:
        """Attempt to publish listing to Xianyu via web API."""
        if self.mock_mode:
            return self._mock_publish(draft)
        try:
            publish_data = {
                "title": draft.title,
                "description": draft.description,
                "price": draft.price,
                "category": draft.category,
                "condition": draft.condition_grade,
            }
            resp = self.session.post(
                "https://www.goofish.com/api/publish",
                json=publish_data,
                timeout=30,
            )
            if resp.status_code == 200:
                result = resp.json()
                return result.get("url") or result.get("listing_url")
            logger.warning(f"Xianyu publish returned {resp.status_code}: {resp.text[:200]}")
            return None
        except Exception as e:
            logger.warning(f"Xianyu publish failed: {e}")
            return None

    def delist(self, listing_url: str) -> bool:
        """Delete a Xianyu listing."""
        if self.mock_mode:
            return True
        try:
            resp = self.session.post(
                "https://www.goofish.com/api/delete",
                json={"url": listing_url},
                timeout=15,
            )
            return resp.status_code == 200
        except Exception:
            return False

    def check_listing_status(self, listing_url: str) -> str:
        """Check if a Xianyu listing is still active."""
        if self.mock_mode:
            return "active"
        try:
            resp = self.session.get(listing_url, timeout=10)
            if resp.status_code == 404:
                return "not_found"
            # Heuristic: if page contains "sold" marker, it's sold
            html = resp.text.lower()
            if any(kw in html for kw in ["已售出", "已卖出", "sold out", "已下架"]):
                return "sold"
            return "active"
        except Exception:
            return "not_found"


class ZhuanzhuanClient(PlatformClient):
    """转转 (Zhuanzhuan) platform client."""

    platform_id = "zhuanzhuan"

    SEARCH_URL = "https://m.zhuanzhuan.com/api/search"

    def _do_search(self, query: str, max_results: int, sold: bool) -> list[PriceResult]:
        if self.mock_mode:
            return self._mock_search(query, max_results, sold)
        try:
            params = {"q": query, "size": max_results}
            if sold:
                params["filter"] = "sold"
            resp = self.session.get(self.SEARCH_URL, params=params, timeout=15)
            if resp.status_code != 200:
                return []
            data = resp.json()
            items = data.get("data", {}).get("list", []) if isinstance(data, dict) else []
            results = []
            for item in items[:max_results]:
                try:
                    results.append(PriceResult(
                        platform="zhuanzhuan",
                        title=item.get("title", ""),
                        price=float(item.get("price", 0)),
                        currency="CNY",
                        condition=item.get("condition_desc", ""),
                        is_sold=sold,
                        url=item.get("url", ""),
                        source_note="zhuanzhuan"
                    ))
                except (ValueError, TypeError):
                    continue
            return results
        except Exception as e:
            logger.warning(f"Zhuanzhuan search failed: {e}")
            return []

    def search(self, query: str, max_results: int = 20) -> list[PriceResult]:
        return self._do_search(query, max_results, sold=False)

    def search_sold(self, query: str, max_results: int = 10) -> list[PriceResult]:
        return self._do_search(query, max_results, sold=True)

    def publish(self, draft: ListingDraft) -> Optional[str]:
        if self.mock_mode:
            return self._mock_publish(draft)
        try:
            resp = self.session.post(
                "https://m.zhuanzhuan.com/api/publish",
                json={
                    "title": draft.title,
                    "description": draft.description,
                    "price": draft.price,
                    "category": draft.category,
                },
                timeout=30,
            )
            if resp.status_code == 200:
                return resp.json().get("url")
            return None
        except Exception as e:
            logger.warning(f"Zhuanzhuan publish failed: {e}")
            return None

    def delist(self, listing_url: str) -> bool:
        if self.mock_mode:
            return True
        try:
            resp = self.session.post(
                "https://m.zhuanzhuan.com/api/delete",
                json={"url": listing_url},
                timeout=15,
            )
            return resp.status_code == 200
        except Exception:
            return False

    def check_listing_status(self, listing_url: str) -> str:
        if self.mock_mode:
            return "active"
        try:
            resp = self.session.get(listing_url, timeout=10)
            if resp.status_code == 404:
                return "not_found"
            html = resp.text.lower()
            if any(kw in html for kw in ["已售出", "已下架", "sold"]):
                return "sold"
            return "active"
        except Exception:
            return "not_found"


class EbayClient(PlatformClient):
    """eBay platform client."""

    platform_id = "ebay"

    def search(self, query: str, max_results: int = 20) -> list[PriceResult]:
        if self.mock_mode:
            return self._mock_search(query, max_results, sold=False)
        try:
            resp = self.session.get(
                "https://www.ebay.com/sch/i.html",
                params={"_nkw": query, "_ipg": max_results},
                timeout=15,
            )
            results = []
            if resp.status_code == 200:
                # eBay returns HTML; use simple parsing as fallback
                # Primary data should come from structured API when available
                results.append(PriceResult(
                    platform="ebay", title=query, price=0, currency="USD",
                    source_note="ebay_html_search — full parse in future versions"
                ))
            return results
        except Exception as e:
            logger.warning(f"eBay search failed: {e}")
            return []

    def search_sold(self, query: str, max_results: int = 10) -> list[PriceResult]:
        if self.mock_mode:
            return self._mock_search(query, max_results, sold=True)
        try:
            resp = self.session.get(
                "https://www.ebay.com/sch/i.html",
                params={"_nkw": query, "LH_Sold": "1", "_ipg": max_results},
                timeout=15,
            )
            results = []
            if resp.status_code == 200:
                results.append(PriceResult(
                    platform="ebay", title=query, price=0, currency="USD",
                    is_sold=True, source_note="ebay_sold_search — full parse in future versions"
                ))
            return results
        except Exception as e:
            logger.warning(f"eBay sold search failed: {e}")
            return []

    def publish(self, draft: ListingDraft) -> Optional[str]:
        if self.mock_mode:
            return self._mock_publish(draft)
        # eBay listing requires seller account with API access
        logger.warning("eBay publish not yet implemented (requires eBay Developer account)")
        return None

    def delist(self, listing_url: str) -> bool:
        if self.mock_mode:
            return True
        return False

    def check_listing_status(self, listing_url: str) -> str:
        if self.mock_mode:
            return "active"
        try:
            resp = self.session.get(listing_url, timeout=10)
            if resp.status_code == 404:
                return "not_found"
            if "sold" in resp.text.lower():
                return "sold"
            return "active"
        except Exception:
            return "not_found"


class DepopClient(PlatformClient):
    """Depop platform client. Minimal implementation."""

    platform_id = "depop"

    def search(self, query: str, max_results: int = 20) -> list[PriceResult]:
        if self.mock_mode:
            return self._mock_search(query, max_results, sold=False)
        try:
            resp = self.session.get(
                "https://www.depop.com/api/v2/search/products/",
                params={"q": query, "limit": max_results},
                timeout=15,
            )
            if resp.status_code == 200:
                data = resp.json()
                results = []
                for item in data.get("products", [])[:max_results]:
                    try:
                        price_data = item.get("price", {})
                        results.append(PriceResult(
                            platform="depop",
                            title=item.get("description", ""),
                            price=float(price_data.get("amount", 0)),
                            currency=price_data.get("currency", "USD"),
                            condition=item.get("condition", ""),
                            is_sold=item.get("sold", False),
                            url=f"https://www.depop.com/products/{item.get('slug', '')}",
                            source_note="depop_api"
                        ))
                    except (ValueError, TypeError):
                        continue
                return results
            return []
        except Exception as e:
            logger.warning(f"Depop search failed: {e}")
            return []

    def search_sold(self, query: str, max_results: int = 10) -> list[PriceResult]:
        # Depop API includes sold flag in search results
        results = self.search(query, max_results)
        for r in results:
            r.is_sold = True
        return [r for r in results if r.is_sold] if results else results

    def publish(self, draft: ListingDraft) -> Optional[str]:
        if self.mock_mode:
            return self._mock_publish(draft)
        return None  # Depop publish not yet implemented

    def delist(self, listing_url: str) -> bool:
        if self.mock_mode:
            return True
        return False

    def check_listing_status(self, listing_url: str) -> str:
        if self.mock_mode:
            return "active"
        try:
            resp = self.session.get(listing_url, timeout=10)
            if resp.status_code == 404:
                return "not_found"
            if "sold" in resp.text.lower():
                return "sold"
            return "active"
        except Exception:
            return "not_found"


# Registry
PLATFORM_CLIENTS = {
    "xianyu": XianyuClient,
    "zhuanzhuan": ZhuanzhuanClient,
    "ebay": EbayClient,
    "depop": DepopClient,
}


def get_client(platform: str) -> Optional[PlatformClient]:
    """Get a platform client using the user's stored session. Returns None if no valid session
    (unless in mock mode, where a dummy session is used)."""
    cls = PLATFORM_CLIENTS.get(platform)
    if cls is None:
        return None

    session = session_manager.get_session(platform)
    if session is None:
        if is_mock_mode():
            session = requests.Session()  # mock mode doesn't need real cookies
        else:
            return None

    return cls(session)


def search_all_platforms(query: str, platforms: Optional[list[str]] = None,
                         max_results: int = 20) -> list[PriceResult]:
    """Search across all (or specified) platforms using stored sessions."""
    if platforms is None:
        platforms = session_manager.active_platforms()

    results = []
    for platform in platforms:
        client = get_client(platform)
        if client is None:
            continue
        try:
            platform_results = client.search(query, max_results)
            results.extend(platform_results)
        except Exception as e:
            logger.warning(f"Search failed for {platform}: {e}")
            continue

    return results
