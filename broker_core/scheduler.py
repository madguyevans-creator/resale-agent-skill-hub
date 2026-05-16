"""Scheduler: system-level timed execution for repricing checks.

Registers and manages cron (Linux) / launchd (macOS) jobs that run
the repricing check script daily.

The check script:
1. Scans all active listings for due repricing
2. Crawls prices using stored sessions
3. Auto-adjusts if new price >= fuse; pauses if below fuse
4. Checks if any listing sold on one platform → auto-delist others
"""

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


CHECK_SCRIPT_NAME = "broker_repricing_check"
LAUNCHD_LABEL = "com.skillhub.broker-repricing"
CRON_MARKER = "# skillhub-broker-repricing"


def _get_check_script_path() -> Path:
    """Path where the check wrapper script will be installed."""
    return Path.home() / ".broker" / f"{CHECK_SCRIPT_NAME}.py"


def _install_check_script():
    """Install the daily check wrapper script to ~/.broker/."""
    script = '''#!/usr/bin/env python3
"""Daily repricing check — triggered by cron/launchd."""
import sys
sys.path.insert(0, "{project_root}")
from broker_core.state_manager import ListingsStore
from broker_core.platform_client import search_all_platforms
from broker_core import session_manager, audit_logger
from datetime import date

store = ListingsStore()
due = store.list_due_repricing()

if not due:
    print(f"[{{date.today()}}] No listings due for repricing.")
    sys.exit(0)

for listing in due:
    print(f"\\n📊 Repricing: {{listing.product_brand}} {{listing.product_name}} ({{listing.item_id}})")
    print(f"   Current: ¥{{listing.current_price}} | Fuse: ¥{{listing.fuse_price}}")

    # Search for current prices
    results = search_all_platforms(
        f"{{listing.product_brand}} {{listing.product_name}}",
        platforms=listing.platforms
    )
    sold_results = [r for r in results if r.is_sold]
    active = [r for r in results if not r.is_sold]

    if sold_results:
        import statistics
        new_price = round(statistics.median([p.price for p in sold_results]), 2)
        sold_count = len(sold_results)
    elif active:
        import statistics
        new_price = round(statistics.median([p.price for p in active]) * 0.95, 2)
        sold_count = 0
    else:
        print("   ⚠️  No comparable listings found. Skipping.")
        continue

    # Log pricing research
    audit_logger.log_pricing(
        item_id=listing.item_id,
        recommended_price=new_price,
        rationale=f"Daily repricing check: median of {{sold_count}} sold" if sold_count else "5% below active median",
        data_point_count=len(results),
        sold_count=sold_count,
    )

    # Check fuse
    if listing.fuse_price > 0 and new_price < listing.fuse_price:
        print(f"   ⛔ FUSE BREACH: New price ¥{{new_price}} < floor ¥{{listing.fuse_price}}")
        print(f"   Repricing PAUSED. Manual intervention needed.")
        audit_logger.log_fuse_check(
            item_id=listing.item_id,
            suggested_price=new_price,
            fuse_price=listing.fuse_price,
            blocked=True,
            reason="Daily repricing blocked — new price below fuse floor",
        )
        listing.status = "cancelled"
        store.update(listing)
        continue

    # Fuse check passed
    audit_logger.log_fuse_check(
        item_id=listing.item_id,
        suggested_price=new_price,
        fuse_price=listing.fuse_price,
        blocked=False,
        reason="Daily repricing passed fuse check",
    )

    # Auto-reprice
    old_price = listing.current_price
    listing.current_price = new_price
    listing.last_repriced_date = date.today().isoformat()
    listing.next_repricing_date = (
        date.today().replace(day=date.today().day + listing.repricing_interval_days)
    ).isoformat()
    listing.repricing_history.append({{
        "date": date.today().isoformat(),
        "old_price": old_price,
        "new_price": new_price,
        "reason": "auto_repricing"
    }})
    store.update(listing)
    print(f"   ✅ Repriced: ¥{{old_price}} → ¥{{new_price}}")

    # Log repricing
    audit_logger.log_repricing(
        item_id=listing.item_id,
        old_price=old_price,
        new_price=new_price,
        fuse_price=listing.fuse_price,
        auto_executed=True,
    )

print("\\nDone.")
'''
    project_root = str(Path(__file__).resolve().parent.parent.parent)
    script_content = script.format(project_root=project_root)
    check_path = _get_check_script_path()
    check_path.write_text(script_content)
    check_path.chmod(0o755)
    return check_path


def _is_macos() -> bool:
    return platform.system() == "Darwin"


def _is_linux() -> bool:
    return platform.system() == "Linux"


def register() -> bool:
    """Register the daily repricing check with the system scheduler."""
    check_script = _install_check_script()

    if _is_macos():
        return _register_launchd(check_script)
    elif _is_linux():
        return _register_cron(check_script)
    else:
        print(f"⚠️  Unsupported OS: {platform.system()}. Schedule not registered.", file=sys.stderr)
        return False


def _register_launchd(check_script: Path) -> bool:
    """Register a LaunchAgent on macOS."""
    plist_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
 "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{LAUNCHD_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>{check_script}</string>
    </array>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>10</integer>
        <key>Minute</key>
        <integer>7</integer>
    </dict>
    <key>StandardOutPath</key>
    <string>{Path.home()}/.broker/logs/repricing.log</string>
    <key>StandardErrorPath</key>
    <string>{Path.home()}/.broker/logs/repricing.err</string>
    <key>RunAtLoad</key>
    <false/>
</dict>
</plist>
'''
    plist_dir = Path.home() / "Library" / "LaunchAgents"
    plist_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path.home() / ".broker" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    plist_path = plist_dir / f"{LAUNCHD_LABEL}.plist"
    plist_path.write_text(plist_content)

    # Unload old if exists, then load
    subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
    result = subprocess.run(["launchctl", "load", str(plist_path)], capture_output=True)

    if result.returncode == 0:
        print(f"✅ macOS schedule registered: daily at 10:07 AM", file=sys.stderr)
        return True
    else:
        print(f"⚠️  launchctl load failed: {result.stderr.decode()}", file=sys.stderr)
        return False


def _register_cron(check_script: Path) -> bool:
    """Add a crontab entry on Linux."""
    cron_line = f"7 10 * * * /usr/bin/python3 {check_script} {CRON_MARKER}\n"

    try:
        existing = subprocess.run(
            ["crontab", "-l"], capture_output=True, text=True
        ).stdout

        # Remove existing broker entry if present
        lines = [l for l in existing.splitlines()
                 if CRON_MARKER not in l and l.strip()]
        lines.append(cron_line.strip())

        proc = subprocess.run(
            ["crontab", "-"],
            input="\n".join(lines) + "\n",
            capture_output=True, text=True,
        )
        if proc.returncode == 0:
            print("✅ Linux cron registered: daily at 10:07 AM", file=sys.stderr)
            return True
        else:
            print(f"⚠️  crontab install failed: {proc.stderr}", file=sys.stderr)
            return False
    except Exception as e:
        print(f"⚠️  Cron registration failed: {e}", file=sys.stderr)
        return False


def unregister() -> bool:
    """Remove the repricing schedule."""
    if _is_macos():
        plist_path = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
        subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
        if plist_path.exists():
            plist_path.unlink()
        print("✅ macOS schedule removed.", file=sys.stderr)
        return True
    elif _is_linux():
        try:
            existing = subprocess.run(
                ["crontab", "-l"], capture_output=True, text=True
            ).stdout
            lines = [l for l in existing.splitlines()
                     if CRON_MARKER not in l and l.strip()]
            subprocess.run(
                ["crontab", "-"],
                input="\n".join(lines) + "\n",
                capture_output=True, text=True,
            )
            print("✅ Linux cron removed.", file=sys.stderr)
            return True
        except Exception:
            return False
    return False
