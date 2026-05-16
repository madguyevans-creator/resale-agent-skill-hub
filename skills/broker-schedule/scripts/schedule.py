#!/usr/bin/env python3
"""broker-schedule: Repricing interval & system scheduler (Step 5).

Sets repricing interval and registers the cron/launchd daily check.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from broker_core.state_manager import ListingsStore
from broker_core import scheduler


def main():
    p = argparse.ArgumentParser(description="broker-schedule — Step 5: Repricing Schedule")
    p.add_argument("--item-id", help="Listing item ID")
    p.add_argument("--interval", type=int, help="Repricing interval in days")
    p.add_argument("--status", action="store_true", help="Show schedule status for a listing")
    p.add_argument("--register", action="store_true", help="Register the system scheduler")
    p.add_argument("--unregister", action="store_true", help="Remove the system scheduler")
    args = p.parse_args()

    store = ListingsStore()

    if args.register:
        result = scheduler.register()
        print("Scheduler registered." if result else "Scheduler registration failed.")

    elif args.unregister:
        scheduler.unregister()
        print("Scheduler removed.")

    elif args.item_id and args.interval:
        state = store.get(args.item_id)
        if state is None:
            print(f"❌ Listing {args.item_id} not found")
            return
        state.repricing_interval_days = args.interval
        state.next_repricing_date = (
            date.today().replace(day=date.today().day + args.interval)
        ).isoformat()
        store.update(state)
        print(f"✅ Repricing interval: every {args.interval} days")
        print(f"   Next check: {state.next_repricing_date}")
        # Ensure scheduler is registered
        scheduler.register()

    elif args.item_id and args.status:
        state = store.get(args.item_id)
        if state is None:
            print(f"❌ Listing {args.item_id} not found")
            return
        print(f"📊 {state.product_brand} {state.product_name}")
        print(f"   Interval: every {state.repricing_interval_days} days")
        print(f"   Current price: ¥{state.current_price:,.2f}")
        print(f"   Fuse: ¥{state.fuse_price:,.2f}" if state.fuse_price else "   Fuse: not set")
        print(f"   Next repricing: {state.next_repricing_date or 'not scheduled'}")
        if state.repricing_history:
            print(f"   History: {len(state.repricing_history)} adjustments")

    else:
        # Show overview
        active = store.list_active()
        print(f"Active listings: {len(active)}")
        for s in active:
            print(f"  {s.item_id}: every {s.repricing_interval_days}d, next {s.next_repricing_date or 'N/A'}")
        print("\nUse --item-id <id> --interval N to set interval")


if __name__ == "__main__":
    main()
