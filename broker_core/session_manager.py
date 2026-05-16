"""Session manager: browser-based login with cookie persistence.

Handles the "bind account" flow: open a browser, let the user log in
once, save cookies to disk, and reuse them until they expire.

Supports: Xianyu (闲鱼), Zhuanzhuan (转转), eBay, Depop.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

import requests

SESSION_DIR = Path.home() / ".broker" / "sessions"
SESSION_DIR.mkdir(parents=True, exist_ok=True)

PLATFORM_LOGIN_URLS = {
    "xianyu": "https://www.goofish.com/",         # 闲鱼 web
    "zhuanzhuan": "https://m.zhuanzhuan.com/",     # 转转 web
    "ebay": "https://signin.ebay.com/",
    "depop": "https://www.depop.com/login/",
}

PLATFORM_TEST_URLS = {
    "xianyu": "https://www.goofish.com/",
    "zhuanzhuan": "https://m.zhuanzhuan.com/",
    "ebay": "https://www.ebay.com/myeBay",
    "depop": "https://www.depop.com/settings/",
}

COOKIE_FILE_TEMPLATE = "{platform}_session.json"


def _cookie_path(platform: str) -> Path:
    return SESSION_DIR / COOKIE_FILE_TEMPLATE.format(platform=platform)


def _is_expired(platform: str) -> bool:
    """Check if a stored session exists and is not explicitly expired."""
    path = _cookie_path(platform)
    if not path.exists():
        return True
    try:
        data = json.loads(path.read_text())
        created = data.get("created_at", 0)
        # Treat sessions older than 30 days as expired
        if time.time() - created > 30 * 24 * 3600:
            return True
        return False
    except (json.JSONDecodeError, KeyError):
        return True


def get_session(platform: str) -> Optional[requests.Session]:
    """Load a persisted session for the platform. Returns None if expired/absent."""
    if _is_expired(platform):
        return None

    path = _cookie_path(platform)
    try:
        data = json.loads(path.read_text())
        session = requests.Session()
        for name, value in data.get("cookies", {}).items():
            session.cookies.set(name, value)
        session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        return session
    except Exception:
        return None


def login(platform: str) -> Optional[requests.Session]:
    """Open a browser for the user to log in, capture cookies, persist them.

    Returns a requests.Session with cookies loaded, or None on failure.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ImportError(
            "playwright is required for auth. Install: pip install playwright && playwright install chromium"
        )

    login_url = PLATFORM_LOGIN_URLS.get(platform)
    if not login_url:
        raise ValueError(f"Unknown platform: {platform}. Supported: {list(PLATFORM_LOGIN_URLS)}")

    print(f"\n🔐 Opening browser for {platform} login...", file=sys.stderr)
    print(f"   Please log in manually. Cookies will be saved after you close the browser.\n", file=sys.stderr)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(login_url)

        print("⏳ Waiting for login... (close the browser when done)", file=sys.stderr)
        # Wait for the user to close the browser manually
        try:
            page.wait_for_event("close", timeout=300_000)  # 5 min timeout
        except Exception:
            pass
        finally:
            cookies = context.cookies()
            browser.close()

    if not cookies:
        print("⚠️  No cookies captured. Login may have failed.", file=sys.stderr)
        return None

    # Persist cookies
    cookie_dict = {c["name"]: c["value"] for c in cookies}
    _cookie_path(platform).write_text(json.dumps({
        "created_at": int(time.time()),
        "platform": platform,
        "cookies": cookie_dict,
    }, indent=2))

    print(f"✅ Session saved for {platform} ({len(cookies)} cookies)", file=sys.stderr)

    # Return a session
    session = requests.Session()
    for name, value in cookie_dict.items():
        session.cookies.set(name, value)
    return session


def check_session_active(platform: str) -> bool:
    """Check if the stored session is still valid by making a test request."""
    session = get_session(platform)
    if session is None:
        return False

    test_url = PLATFORM_TEST_URLS.get(platform)
    if not test_url:
        return False

    try:
        resp = session.get(test_url, timeout=10, allow_redirects=True)
        # If redirected to login page, session is dead
        return resp.status_code == 200
    except Exception:
        return False


def active_platforms() -> list[str]:
    """Return list of platforms with valid, non-expired sessions.
    In mock mode, returns all known platforms."""
    import os
    if os.environ.get("BROKER_MOCK_MODE", "true").lower() == "true":
        return list(PLATFORM_LOGIN_URLS.keys())
    valid = []
    for platform in PLATFORM_LOGIN_URLS:
        if not _is_expired(platform) and check_session_active(platform):
            valid.append(platform)
    return valid


def remove_session(platform: str):
    """Remove stored session for a platform."""
    path = _cookie_path(platform)
    if path.exists():
        path.unlink()
