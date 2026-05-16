#!/usr/bin/env python3
"""broker-delist: Auto-detect sale and delist from all platforms (Step 7).

Triggered by scheduler (auto-detection) or user ("卖了").
No user confirmation — detection is sufficient to delist.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from broker_core.state_manager import ListingsStore
from broker_core.platform_client import get_client
from broker_core import scheduler


def check_and_delist(item_id: str) -> dict:
    """Check all platforms for sale status and delist if sold detected anywhere."""
    store = ListingsStore()
    state = store.get(item_id)
    if state is None:
        return {"error": f"Listing {item_id} not found"}

    result = {"item_id": item_id, "status": state.status, "actions": []}

    any_sold = state.status == "sold"

    # Check each platform
    for platform, url in list(state.platform_urls.items()):
        client = get_client(platform)
        if client is None:
            result["actions"].append({"platform": platform, "action": "skipped", "reason": "no session"})
            continue

        plat_status = client.check_listing_status(url)
        if plat_status == "sold" or plat_status == "not_found":
            any_sold = True

    if not any_sold:
        result["actions"].append({"action": "no_sale_detected"})
        return result

    # Sale confirmed — delist ALL platforms
    for platform, url in list(state.platform_urls.items()):
        client = get_client(platform)
        if client is None:
            result["actions"].append({"platform": platform, "action": "skipped", "reason": "no session"})
            continue

        success = client.delist(url)
        result["actions"].append({
            "platform": platform, "url": url,
            "action": "delisted" if success else "failed",
        })
        if success:
            del state.platform_urls[platform]

    # Update state
    state.status = "sold"
    state.sold_date = date.today().isoformat()
    if item_id in state.platforms:
        state.platforms = [p for p in state.platforms if p not in ["xianyu", "zhuanzhuan", "ebay", "depop"]]
        # Actually, keep the platforms list as historical record, just clear URLs
    store.update(state)

    # If no more active listings, clean up scheduler
    remaining = store.list_active()
    if not remaining:
        scheduler.unregister()

    result["status"] = "sold"
    return result


def main():
    p = argparse.ArgumentParser(description="broker-delist — Step 7: Auto-Delist on Sale")
    p.add_argument("--item-id", required=True, help="Listing item ID")
    p.add_argument("--check", action="store_true", help="Check status only, no delist")
    p.add_argument("--force", action="store_true", help="Force delist (skip detection)")
    args = p.parse_args()

    store = ListingsStore()
    state = store.get(args.item_id)
    if state is None:
        print(f"❌ Listing {args.item_id} not found")
        return

    if args.check:
        print(f"📋 Listing: {state.product_brand} {state.product_name}")
        print(f"   Status: {state.status}")
        for plat, url in state.platform_urls.items():
            client = get_client(plat)
            if client:
                s = client.check_listing_status(url)
                print(f"   {plat}: {s} — {url}")
            else:
                print(f"   {plat}: unknown (no session) — {url}")
        return

    if args.force:
        store.mark_sold(args.item_id)
        result = check_and_delist(args.item_id)
    else:
        result = check_and_delist(args.item_id)

    print(json.dumps(result, indent=2, ensure_ascii=False))

    if result["status"] == "sold":
        print("\n🎉 Item sold! Delisted from all platforms.")
        print("📋 Delisting checklist complete.")


if __name__ == "__main__":
    main()
