#!/usr/bin/env python3
"""broker-fuse: Price Shield — unbreachable price floor (Step 6)."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from broker_core.state_manager import ListingsStore

RISK_PROFILES = {
    "fast": {"label": "快速出清", "floor_pct": 0.55, "desc": "优先速度，底价较低"},
    "balanced": {"label": "平衡策略", "floor_pct": 0.70, "desc": "兼顾速度与利润"},
    "profit": {"label": "保利润", "floor_pct": 0.85, "desc": "等对的人，底价较高"},
}


def main():
    p = argparse.ArgumentParser(description="broker-fuse — Step 6: Price Shield")
    p.add_argument("--item-id", help="Listing item ID")
    p.add_argument("--set", type=float, help="Set exact floor price")
    p.add_argument("--auto", choices=["fast", "balanced", "profit"], help="Auto-calculate floor")
    p.add_argument("--check", type=float, help="Check if a price breaches the fuse")
    p.add_argument("--view", action="store_true", help="View current fuse for an item")
    args = p.parse_args()

    store = ListingsStore()

    if args.item_id and args.set is not None:
        state = store.get(args.item_id)
        if state is None:
            print(f"❌ Listing {args.item_id} not found")
            return
        if args.set >= state.current_price:
            print(f"⚠️  Floor (¥{args.set:,.2f}) must be below current price (¥{state.current_price:,.2f})")
            return
        state.fuse_price = args.set
        store.update(state)
        print(f"🛡️  Price Shield set: ¥{args.set:,.2f}")
        print(f"   Safe range: ¥{args.set:,.2f} – ¥{state.current_price:,.2f}")
        print(f"   ⛔ AI will never suggest below ¥{args.set:,.2f}")

    elif args.item_id and args.auto:
        state = store.get(args.item_id)
        if state is None:
            print(f"❌ Listing {args.item_id} not found")
            return
        profile = RISK_PROFILES[args.auto]
        floor = round(state.recommended_price * profile["floor_pct"], 2)
        state.fuse_price = floor
        store.update(state)
        print(f"🛡️  {profile['label']}: Floor at ¥{floor:,.2f} ({int(profile['floor_pct']*100)}% of recommended ¥{state.recommended_price:,.2f})")
        print(f"   {profile['desc']}")

    elif args.item_id and args.check is not None:
        state = store.get(args.item_id)
        if state is None:
            print(f"❌ Listing {args.item_id} not found")
            return
        fuse = state.fuse_price
        if not fuse:
            print("⚠️  No fuse set for this listing")
            return
        if args.check < fuse:
            print(f"⛔ BREACH: ¥{args.check:,.2f} < floor ¥{fuse:,.2f}. BLOCKED.")
        else:
            margin = round((args.check - fuse) / fuse * 100, 1)
            print(f"✅ SAFE: ¥{args.check:,.2f} is {margin}% above floor ¥{fuse:,.2f}")

    elif args.item_id and args.view:
        state = store.get(args.item_id)
        if state is None:
            print(f"❌ Listing {args.item_id} not found")
            return
        if state.fuse_price:
            print(f"🛡️  Fuse: ¥{state.fuse_price:,.2f} | Current: ¥{state.current_price:,.2f}")
        else:
            print("⚠️  No fuse set. Set with --set <price> or --auto <profile>")

    else:
        print("Usage: broker-fuse --item-id <id> --set 200  or  --auto balanced  or  --check 150")


if __name__ == "__main__":
    main()
