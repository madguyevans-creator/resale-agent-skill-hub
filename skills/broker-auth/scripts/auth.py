#!/usr/bin/env python3
"""broker-auth: Platform account binding (Step 3).

Opens a browser for the user to log in once, then persists session cookies.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from broker_core import session_manager

PLATFORMS = {
    "xianyu": "闲鱼 Xianyu",
    "zhuanzhuan": "转转 Zhuanzhuan",
    "ebay": "eBay",
    "depop": "Depop",
}


def main():
    p = argparse.ArgumentParser(description="broker-auth — Step 3: Bind Platform Accounts")
    p.add_argument("platform", nargs="?", choices=list(PLATFORMS), help="Platform to bind")
    p.add_argument("--list", action="store_true", help="List bound platforms")
    p.add_argument("--check", choices=list(PLATFORMS), help="Check if session is valid")
    p.add_argument("--all", action="store_true", help="Bind all supported platforms")
    args = p.parse_args()

    if args.list:
        active = session_manager.active_platforms()
        print("🔐 Bound platforms with valid sessions:")
        for plat in active:
            print(f"  ✅ {PLATFORMS.get(plat, plat)}")
        for plat in set(PLATFORMS) - set(active):
            print(f"  ❌ {PLATFORMS.get(plat, plat)} — not bound or expired")
        return

    if args.check:
        valid = session_manager.check_session_active(args.check)
        name = PLATFORMS.get(args.check, args.check)
        if valid:
            print(f"✅ {name}: Session valid")
        else:
            print(f"❌ {name}: Session expired or not found. Re-bind with: broker-auth {args.check}")
        return

    targets = list(PLATFORMS) if args.all else ([args.platform] if args.platform else None)
    if targets is None:
        print("Usage: broker-auth <platform>  or  broker-auth --all  or  broker-auth --list")
        print(f"Platforms: {', '.join(PLATFORMS)}")
        return

    for plat in targets:
        name = PLATFORMS[plat]
        print(f"\n{'='*50}")
        print(f"Binding {name}...")
        try:
            session = session_manager.login(plat)
            if session:
                valid = session_manager.check_session_active(plat)
                print(f"{'✅' if valid else '⚠️ '} {name}: {'Bound successfully' if valid else 'Bound but session may be invalid'}")
            else:
                print(f"❌ {name}: Failed to capture session")
        except ImportError as e:
            print(f"❌ {e}")
            print("   Run: pip install playwright && playwright install chromium")
        except Exception as e:
            print(f"❌ {name}: {e}")


if __name__ == "__main__":
    main()
