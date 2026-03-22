from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
from typing import Any


class BrowserManager:
    DEFAULT_PROFILE_DIR = Path(
        "/home/mabot/.openclaw/workspace/skills/leboncoin-rental/profiles/leboncoin"
    )
    DEFAULT_STATE_FILENAME = "session_state.json"
    DEFAULT_CDP_URL = "http://localhost:9222"

    def __init__(
        self,
        profile_dir: str | Path | None = None,
        session_state_path: str | Path | None = None,
        *,
        headless: bool = False,
        slow_mo_ms: int = 120,
        locale: str = "fr-FR",
        timezone_id: str = "Europe/Paris",
        viewport_width: int = 1440,
        viewport_height: int = 960,
        default_timeout_ms: int = 30_000,
        navigation_timeout_ms: int = 45_000,
        use_chrome_remote: bool = False,
        cdp_url: str | None = None,
    ) -> None:
        self.profile_dir = Path(profile_dir or self.DEFAULT_PROFILE_DIR)
        self.session_state_path = (
            Path(session_state_path) if session_state_path else None
        )
        self.headless = headless
        self.slow_mo_ms = slow_mo_ms
        self.locale = locale
        self.timezone_id = timezone_id
        self.viewport = {"width": viewport_width, "height": viewport_height}
        self.default_timeout_ms = default_timeout_ms
        self.navigation_timeout_ms = navigation_timeout_ms
        self.use_chrome_remote = use_chrome_remote
        self.cdp_url = cdp_url or self.DEFAULT_CDP_URL

        self._playwright: Any = None
        self._context: Any = None
        self._browser: Any = None

    def _resolve_state_file(self, state_file: str | Path | None = None) -> Path:
        if state_file is not None:
            return Path(state_file)
        if self.session_state_path is not None:
            return self.session_state_path
        return self.profile_dir / self.DEFAULT_STATE_FILENAME

    def get_context(self) -> Any:
        if self._context is not None:
            return self._context

        try:
            sync_api = import_module("playwright.sync_api")
            sync_playwright = sync_api.sync_playwright
        except ImportError as exc:
            raise RuntimeError(
                "playwright is not installed. Run: pip install playwright && playwright install chromium"
            ) from exc

        # 方案 1: 连接到现有的 Chrome 浏览器（通过 CDP）
        if self.use_chrome_remote:
            return self._get_chrome_remote_context(sync_playwright)

        # 方案 2: 启动新的 Chromium 实例
        return self._get_chromium_context(sync_playwright)

    def _get_chrome_remote_context(self, sync_playwright) -> Any:
        """连接到已运行的 Chrome 浏览器（通过 CDP 协议）

        使用方法:
        1. 启动 Chrome（带调试端口）:
           Windows: "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" --remote-debugging-port=9222
           macOS:   /Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome --remote-debugging-port=9222
           Linux:   google-chrome --remote-debugging-port=9222

        2. 在 Chrome 中登录 Leboncoin
        3. 运行本程序，设置 use_chrome_remote=True
        """
        print(f"正在连接到 Chrome 浏览器 (CDP: {self.cdp_url})...")

        self._playwright = sync_playwright().start()

        # 连接到现有 Chrome
        self._browser = self._playwright.chromium.connect_over_cdp(
            self.cdp_url,
            timeout=30000
        )

        # 使用第一个上下文（通常是默认的）
        if self._browser.contexts:
            self._context = self._browser.contexts[0]
        else:
            # 如果没有上下文，创建一个新的（但这不应该发生）
            self._context = self._browser.new_context(
                viewport=self.viewport,
                locale=self.locale,
                timezone_id=self.timezone_id,
            )

        self._context.set_default_timeout(self.default_timeout_ms)
        self._context.set_default_navigation_timeout(self.navigation_timeout_ms)

        print("✓ 成功连接到 Chrome 浏览器")
        print("  提示：不要关闭 Chrome 窗口，程序会自动管理连接")

        return self._context

    def _get_chromium_context(self, sync_playwright) -> Any:
        """启动新的 Chromium 实例"""
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()

        # Anti-detection flags to bypass bot detection
        chromium_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-web-security",
            "--disable-features=IsolateOrigins,site-per-process",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-default-apps",
            "--disable-sync",
            "--no-first-run",
            "--disable-software-rasterizer",
            "--disable-gpu-sandbox",
            "--disable-accelerated-2d-canvas",
            "--disable-logging",
            "--log-level=3",
        ]

        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self.profile_dir),
            headless=self.headless,
            viewport=self.viewport,
            locale=self.locale,
            timezone_id=self.timezone_id,
            slow_mo=self.slow_mo_ms,
            args=chromium_args,
            ignore_default_args=["--enable-automation"],
        )
        self._context.set_default_timeout(self.default_timeout_ms)
        self._context.set_default_navigation_timeout(self.navigation_timeout_ms)

        # Inject scripts to hide automation signatures
        self._context.add_init_script("""
            // Override the navigator.webdriver property
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });

            // Override permissions
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                    Promise.resolve({ state: Notification.permission }) :
                    originalQuery(parameters)
            );

            // Override plugins to look more like a real browser
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });

            // Override languages
            Object.defineProperty(navigator, 'languages', {
                get: () => ['fr-FR', 'fr', 'en-US', 'en']
            });
        """)

        return self._context

    def close(self) -> None:
        """关闭浏览器连接

        注意：当 use_chrome_remote=True 时，只断开连接，不关闭 Chrome 浏览器
        """
        if self._context is not None:
            # 如果是远程 Chrome，只断开连接，不关闭浏览器
            if self.use_chrome_remote and self._browser:
                self._context.close()
                self._browser.close()
                self._browser = None
            else:
                self._context.close()
            self._context = None

        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None

    def save_session(self, state_file: str | Path | None = None) -> Path:
        context = self.get_context()
        state_path = self._resolve_state_file(state_file)
        state_path.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(state_path))
        return state_path

    def restore_session(self, state_file: str | Path | None = None) -> bool:
        state_path = self._resolve_state_file(state_file)
        if not state_path.exists():
            return False

        context = self.get_context()
        with state_path.open("r", encoding="utf-8") as handle:
            storage_state = json.load(handle)

        cookies = storage_state.get("cookies", [])
        if cookies:
            context.add_cookies(cookies)

        origins = storage_state.get("origins", [])
        if origins:
            context.add_init_script(
                """
                ({ origins }) => {
                    const byOrigin = new Map(origins.map((entry) => [entry.origin, entry.localStorage || []]));
                    const applyLocalStorage = () => {
                        const localItems = byOrigin.get(window.location.origin) || [];
                        for (const item of localItems) {
                            window.localStorage.setItem(item.name, item.value);
                        }
                    };
                    applyLocalStorage();
                    window.addEventListener("DOMContentLoaded", applyLocalStorage, { once: true });
                }
                """,
                arg={"origins": origins},
            )

        return True

    def __enter__(self) -> "BrowserManager":
        self.get_context()
        return self

    def clear_cookies(self) -> None:
        """Clear all cookies from the browser context."""
        if self._context is not None:
            self._context.clear_cookies()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
