#!/usr/bin/env python3
"""broker-price: Authenticated multi-platform price research (Step 2).

Searches bound platforms using stored user sessions. Falls back to
generating WebSearch queries if session-based search fails.
"""

import argparse
import json
import statistics
import sys
from datetime import date
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from broker_core.platform_client import (
    search_all_platforms, get_client, PriceResult,
)
from broker_core import session_manager


@dataclass
class PriceReport:
    product_summary: str
    research_date: str
    platforms_searched: list[str] = field(default_factory=list)
    price_range_low: float = 0
    price_range_high: float = 0
    median_active_price: float = 0
    median_sold_price: Optional[float] = None
    recommended_price: float = 0
    data_point_count: int = 0
    sold_count: int = 0
    market_sentiment: str = ""
    rationale: str = ""
    data_points: list[PriceResult] = field(default_factory=list)
    fallback_used: bool = False


def build_websearch_queries(product: dict, platforms: list[str]) -> dict:
    """Build WebSearch fallback queries per platform."""
    brand = product.get("brand", "")
    name = product.get("product_name", "")
    model = product.get("model", "")
    q = f"{brand} {name} {model}".strip()
    queries = {}
    for plat in platforms:
        if plat == "xianyu":
            queries["xianyu"] = f"site:goofish.com {q} 价格"
        elif plat == "zhuanzhuan":
            queries["zhuanzhuan"] = f"site:zhuanzhuan.com {q} 价格"
        elif plat == "ebay":
            queries["ebay"] = f"site:ebay.com {q} used price sold"
        elif plat == "depop":
            queries["depop"] = f"site:depop.com {q} sold price"
    return queries


def research(product: dict, platforms: Optional[list[str]] = None) -> PriceReport:
    """Run price research across platforms."""
    brand = product.get("brand", "")
    name = product.get("product_name", "")
    model = product.get("model", "")
    query = f"{brand} {name} {model}".strip()

    report = PriceReport(
        product_summary=query,
        research_date=date.today().isoformat(),
    )

    # Try session-based search first
    results = search_all_platforms(query, platforms)
    report.data_points = results

    if results:
        return _build_report(report, results, fallback=False)

    # Fallback: no session-based results, generate WebSearch queries
    if platforms is None:
        platforms = list(session_manager.PLATFORM_LOGIN_URLS.keys())
    report.platforms_searched = platforms
    report.fallback_used = True
    report.rationale = (
        "No session-based results found. Consider binding platform accounts "
        "via broker-auth for more accurate pricing data."
    )
    report.data_sources_note = (
        "WebSearch fallback queries generated. Use Claude Code WebSearch "
        "to manually search these queries."
    )
    return report


def _build_report(report: PriceReport, results: list[PriceResult], fallback: bool) -> PriceReport:
    """Build a complete report from search results."""
    sold = [r for r in results if r.is_sold]
    active = [r for r in results if not r.is_sold]
    all_prices = [r.price for r in results if r.price > 0]

    report.data_point_count = len(results)
    report.sold_count = len(sold)
    report.platforms_searched = list(set(r.platform for r in results))
    report.fallback_used = fallback

    if all_prices:
        report.price_range_low = min(all_prices)
        report.price_range_high = max(all_prices)

    if active:
        report.median_active_price = round(statistics.median([r.price for r in active if r.price > 0]), 2)

    if sold:
        sold_prices = [r.price for r in sold if r.price > 0]
        report.median_sold_price = round(statistics.median(sold_prices), 2)
        report.recommended_price = report.median_sold_price
        report.rationale = f"Median of {len(sold)} actually-sold comparable items."
    elif active:
        active_prices = [r.price for r in active if r.price > 0]
        median = statistics.median(active_prices)
        report.recommended_price = round(median * 0.95, 2)
        report.rationale = f"No sold data. 5% below active median (¥{median}) for competitiveness."
    else:
        report.rationale = "Insufficient data for recommendation."

    # Market sentiment
    if sold and active:
        ratio = len(sold) / len(active)
        if ratio > 1.5:
            report.market_sentiment = "seller_favorable — high turnover, can price confidently"
        elif ratio < 0.5:
            report.market_sentiment = "buyer_favorable — high supply, price competitively"
        else:
            report.market_sentiment = "balanced — steady market"

    return report


def format_report(report: PriceReport) -> str:
    lines = [
        "## 🔍 Transparency Price Report",
        "",
        f"**Product**: {report.product_summary}",
        f"**Date**: {report.research_date}",
        f"**Platforms**: {', '.join(report.platforms_searched) if report.platforms_searched else 'None'}",
        "",
        "| Metric | Value |",
        "|--------|-------|",
    ]
    if report.price_range_low:
        lines.append(f"| Price Range | ¥{report.price_range_low:,.2f} – ¥{report.price_range_high:,.2f} |")
    if report.median_active_price:
        lines.append(f"| Median Active | ¥{report.median_active_price:,.2f} |")
    if report.median_sold_price:
        lines.append(f"| Median Sold | ¥{report.median_sold_price:,.2f} |")
    lines.extend([
        f"| Data Points | {report.data_point_count} ({report.sold_count} sold) |",
        f"| Market | {report.market_sentiment or 'N/A'} |",
        "",
        f"### 💰 Recommended Price: ¥{report.recommended_price:,.2f}",
        "",
        report.rationale,
    ])
    if report.fallback_used:
        lines.extend(["", "⚠️ **Fallback mode**: No session-based results. Run `broker-auth` to bind platforms for more accurate data."])
    if report.data_points:
        lines.extend(["", "### Data Points", "", "| Platform | Price | Sold? |", "|----------|-------|-------|"])
        for dp in report.data_points[:15]:
            lines.append(f"| {dp.platform} | ¥{dp.price:,.2f} | {'✅ Sold' if dp.is_sold else 'Active'} |")
    lines.extend(["", "---", "Adjust price or **confirm** to proceed."])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="broker-price — Step 2: Price Research")
    p.add_argument("--product", help="Product JSON string")
    p.add_argument("--product-file", help="Path to product JSON file")
    p.add_argument("--platforms", help="Comma-separated platforms (default: all bound)")
    p.add_argument("--output", default="markdown", choices=["json", "markdown"])
    args = p.parse_args()

    if args.product_file:
        with open(args.product_file) as f:
            product = json.load(f)
    elif args.product:
        product = json.loads(args.product)
    else:
        product = {}

    platforms = [x.strip() for x in args.platforms.split(",")] if args.platforms else None
    report = research(product, platforms)

    if args.output == "json":
        websearch = build_websearch_queries(product, platforms or list(session_manager.PLATFORM_LOGIN_URLS))
        out = {
            "product_summary": report.product_summary,
            "recommended_price": report.recommended_price,
            "median_sold_price": report.median_sold_price,
            "median_active_price": report.median_active_price,
            "price_range_low": report.price_range_low,
            "price_range_high": report.price_range_high,
            "data_point_count": report.data_point_count,
            "sold_count": report.sold_count,
            "market_sentiment": report.market_sentiment,
            "rationale": report.rationale,
            "fallback_used": report.fallback_used,
            "websearch_queries": websearch,
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(format_report(report))


if __name__ == "__main__":
    main()
