from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import parse_qs, urlparse

from ..browser.humanization import random_pause, gentle_scroll
from ..browser.manager import BrowserManager
from ..llm.extractor import ExtractionError, extract_renter_info
from ..parsers import parse_message_html

from .base import MessageSource, ParsedMessage, ReplyResult, SourceMessage


class LeboncoinLoginError(RuntimeError):
    pass


class LeboncoinManualInterventionRequired(LeboncoinLoginError):
    pass


LoginState = Literal[
    "authenticated",
    "requires_credentials",
    "failed",
    "manual_intervention_required",
    "unknown",
]

MessagesNavigationState = Literal[
    "messages",
    "auth_required",
    "manual_intervention_required",
    "unknown",
]


@dataclass(frozen=True)
class LeboncoinLoginConfig:
    login_url: str
    inbox_url: str
    account_url: str
    home_url: str
    email_env_var: str
    password_env_var: str
    login_timeout_ms: int


DEFAULT_LOGIN_SELECTORS: dict[str, tuple[str, ...]] = {
    "login_form": (
        'form[action*="connexion"]',
        'form[action*="login"]',
        "form:has(input[type='password'])",
    ),
    "email_input": (
        "input[type='email']",
        "input[name='email']",
        "input#email",
    ),
    "password_input": (
        "input[type='password']",
        "input[name='password']",
        "input#password",
    ),
    "submit_button": (
        "button[type='submit']",
        "button:has-text('Se connecter')",
        "button:has-text('Connexion')",
    ),
    "logout_hint": (
        "a[href*='deconnexion']",
        "button:has-text('Se deconnecter')",
        "button:has-text('Deconnexion')",
    ),
    "account_hint": (
        "a[href*='/compte']",
        "button[aria-label*='Compte']",
    ),
    "error_banner": (
        "[role='alert']",
        "[data-qa-id*='error']",
        ".error",
    ),
    "captcha_hint": (
        "iframe[src*='captcha']",
        "[data-sitekey]",
        "#captcha",
    ),
    "manual_check_hint": (
        "input[name*='otp']",
        "input[id*='otp']",
        "input[autocomplete='one-time-code']",
    ),
    "messages_hint": (
        "[data-qa-id*='conversation']",
        "[data-qa-id*='thread']",
        "[data-testid*='conversation']",
        "[data-testid*='thread']",
        "h1:has-text('Messages')",
        "h1:has-text('Messagerie')",
    ),
    "messages_entry": (
        "a[href*='/messages']",
        "a[href*='/messagerie']",
        "a[aria-label*='Messages']",
        "a[aria-label*='Messagerie']",
        "[data-qa-id*='messages'] a",
        "[data-testid*='messages'] a",
        "nav a[href*='/messages']",
        "header a[href*='/messages']",
    ),
}

DEFAULT_INBOX_SELECTORS: dict[str, tuple[str, ...]] = {
    "thread_items": (
        # Leboncoin uses Next.js with dynamic class names - use href-based selectors
        "a[href*='/messages/id/']",
        "a[href*='/messagerie/id/']",
        # Try role-based selectors
        "[role='listitem']",
        # Fallback to article/section elements
        "article",
        "section",
        # Legacy selectors (may still work on some pages)
        "[data-qa-id*='conversation']",
        "[data-testid*='conversation']",
        "[class*='conversation']",
    ),
    "unread_markers": (
        # ARIA labels
        "[aria-label*='non lu']",
        "[aria-label*='unread']",
        # Data attributes
        "[data-qa-id*='unread']",
        "[data-testid*='unread']",
        # Class-based markers
        "[class*='unread']",
        "[class*='isUnread']",
        "[class*='non-lu']",
        "[class*='nonlu']",
        # Style-based: orange left border is Leboncoin's unread indicator
        "[style*='border-left'][style*='orange']",
        "[style*='background-color'][style*='rgb(232']",
    ),
    "sender": (
        # Data attributes
        "[data-qa-id*='sender']",
        "[data-testid*='sender']",
        # Class-based
        "[class*='sender']",
        "[class*='author']",
        "[class*='name']",
        # Semantic elements
        "strong",
        "h2",
        "h3",
        "h4",
    ),
    "timestamp": (
        # Semantic time element
        "time",
        # Data attributes
        "[data-qa-id*='date']",
        "[data-testid*='date']",
        # Class-based
        "[class*='date']",
        "[class*='time']",
        "[class*='timestamp']",
    ),
    "preview_text": (
        # Data attributes
        "[data-qa-id*='preview']",
        "[data-qa-id*='last-message']",
        "[data-testid*='preview']",
        # Class-based
        "[class*='preview']",
        "[class*='snippet']",
        # Fallback to paragraph elements
        "p",
        "span",
    ),
    "thread_link": (
        "a[href*='/messages']",
        "a[href*='/messagerie']",
        "a[href*='/messaging']",
    ),
}

DEFAULT_MESSAGE_DETAIL_SELECTORS: dict[str, tuple[str, ...]] = {
    "thread_open_targets": (
        "a[href*='/messages']",
        "a[href*='/messagerie']",
        "a[href*='/messaging']",
        "button[data-qa-id*='conversation']",
        "button[data-testid*='conversation']",
        "button",
    ),
    "detail_ready": (
        "[data-qa-id*='message-content']",
        "[data-qa-id*='message-detail']",
        "[data-qa-id*='conversation-content']",
        "[data-testid*='message-content']",
        "[data-testid*='message-detail']",
        "[class*='messageContent']",
        "[class*='conversationContent']",
        "main [data-qa-id*='message']",
        "main article",
    ),
}

DEFAULT_REPLY_COMPOSER_SELECTORS: tuple[str, ...] = (
    "textarea",
    "textarea[name*='message']",
    "textarea[placeholder*='message']",
    "textarea[aria-label*='message']",
    "div[contenteditable='true']",
    "[data-qa-id*='reply-input']",
    "[data-testid*='reply-input']",
)

DEFAULT_REPLY_SEND_BUTTON_SELECTORS: tuple[str, ...] = (
    "button[type='submit']",
    "button:has-text('Envoyer')",
    "button:has-text('envoyer')",
    "[data-qa-id*='send']",
    "[data-testid*='send']",
)

DEFAULT_REPLY_SENT_MARKER_SELECTORS: tuple[str, ...] = (
    "[data-qa-id*='message-item']",
    "[data-testid*='message-item']",
    "[class*='message']",
    "article",
)

THREAD_ID_ATTRIBUTE_CANDIDATES = (
    "data-conversation-id",
    "data-thread-id",
    "data-id",
    "id",
)

MESSAGE_ID_ATTRIBUTE_CANDIDATES = (
    "data-message-id",
    "data-last-message-id",
)

UNREAD_CLASS_MARKERS = (
    "unread",
    "isunread",
    "non-lu",
    "nonlu",
)


LOGIN_FAILURE_MARKERS = (
    "identifiants incorrects",
    "mot de passe incorrect",
    "adresse e-mail invalide",
    "erreur",
)

CHALLENGE_MARKERS = (
    "captcha",
    "datadome",
    "data-dome",
    "human verification",
    "verify you are human",
    "i am human",
    "unusual traffic",
    "access denied",
    "device verification",
    "verify your device",
    "verification",
    "vérification",
    "verification de l'appareil",
    "vérification de l'appareil",
    "code de verification",
    "code de vérification",
    "one-time code",
    "otp",
)

MESSAGE_URL_MARKERS = (
    "/messages",
    "/messagerie",
    "/messaging",
)


def detect_captcha(url: str, html: str) -> bool:
    normalized_url = (url or "").lower()
    normalized_html = (html or "").lower()
    combined = f"{normalized_url}\n{normalized_html}"
    return any(marker in combined for marker in CHALLENGE_MARKERS)


def detect_login_state_from_snapshot(url: str, html: str) -> LoginState:
    normalized_url = (url or "").lower()
    normalized_html = (html or "").lower()

    authenticated_url_markers = (
        "/messages",
        "/messagerie",
        "/messaging",
        "/compte",
        "/mes-annonces",
    )
    if (
        any(marker in normalized_url for marker in authenticated_url_markers)
        and ("auth.leboncoin.fr/login" not in normalized_url)
        and ("/connexion" not in normalized_url)
    ):
        if detect_captcha(normalized_url, normalized_html):
            return "manual_intervention_required"
        return "authenticated"

    if detect_captcha(normalized_url, normalized_html):
        return "manual_intervention_required"

    if any(marker in normalized_html for marker in LOGIN_FAILURE_MARKERS):
        return "failed"

    if "auth.leboncoin.fr/login" in normalized_url:
        return "requires_credentials"

    if (
        'type="password"' in normalized_html
        or "type='password'" in normalized_html
        or "se connecter" in normalized_html
    ):
        return "requires_credentials"

    return "unknown"


def detect_messages_navigation_state_from_snapshot(
    url: str,
    html: str,
) -> MessagesNavigationState:
    normalized_url = (url or "").lower()

    # Check if we're on the messages page (but NOT a specific message detail)
    # Message detail URLs look like: /messages/id/xxx or /messages/xxx
    # Message list URL is: /messages or /messagerie (without /id/ in path)
    is_message_list_url = (
        any(marker in normalized_url for marker in MESSAGE_URL_MARKERS)
        and "/id/" not in normalized_url
        and "auth.leboncoin.fr/login" not in normalized_url
    )

    # If URL contains /messages/id/ or similar, we're on a detail page, not the list
    is_message_detail = (
        "/messages/id/" in normalized_url
        or "/messagerie/id/" in normalized_url
        or "/messaging/id/" in normalized_url
    )

    if is_message_detail:
        # We're on a message detail page, not the list
        return "messages"  # Treat as authenticated but on wrong page

    if is_message_list_url:
        if detect_captcha(normalized_url, html):
            return "manual_intervention_required"
        return "messages"

    login_state = detect_login_state_from_snapshot(url, html)
    if login_state == "manual_intervention_required":
        return "manual_intervention_required"
    if login_state in {"requires_credentials", "failed"}:
        return "auth_required"

    return "unknown"


class LeboncoinSource(MessageSource):
    source_name = "leboncoin"

    DEFAULT_LOGIN_CONFIG = LeboncoinLoginConfig(
        login_url="https://auth.leboncoin.fr/login",
        inbox_url="https://www.leboncoin.fr/messages",
        account_url="https://www.leboncoin.fr/compte",
        home_url="https://www.leboncoin.fr",
        email_env_var="LEBONCOIN_EMAIL",
        password_env_var="LEBONCOIN_PASSWORD",
        login_timeout_ms=45_000,
    )

    def __init__(
        self,
        *,
        settings_path: str | Path | None = None,
        browser_manager: BrowserManager | None = None,
        headless: bool | None = None,
        use_chrome_remote: bool = False,
        cdp_url: str | None = None,
    ) -> None:
        skill_root = Path(__file__).resolve().parents[2]
        self.settings_path = Path(
            settings_path or skill_root / "config" / "settings.yaml"
        )
        self._settings = self._load_settings(self.settings_path)
        self.login_config = self._build_login_config(self._settings)

        # Resolve headless: explicit param > config > default (False for anti-detection)
        if headless is not None:
            resolved_headless = headless
        else:
            # Check config file first
            config_headless = self._settings.get("browser_headless")
            if config_headless is not None:
                # Parse YAML-style boolean: false/False/0 -> False, true/True/1 -> True
                resolved_headless = self._parse_yaml_bool(config_headless)
            else:
                # Default to False for anti-detection (match openclaw-flight-search)
                resolved_headless = False

        profile_dir = self._resolve_profile_dir(skill_root, self._settings)
        self.browser_manager = browser_manager or BrowserManager(
            profile_dir=profile_dir,
            headless=resolved_headless,
            use_chrome_remote=use_chrome_remote,
            cdp_url=cdp_url,
        )
        self._context: Any = None
        self._page: Any = None

    def connect(self, *, clear_cookies: bool = False) -> None:
        """Connect to browser and optionally clear cookies.

        Args:
            clear_cookies: If True, clear all cookies before connecting.
                          This helps avoid stale captcha/verification states.
        """
        self._context = self.browser_manager.get_context()
        if clear_cookies:
            self.browser_manager.clear_cookies()
            print("✓ Cookie 已清空")
        if getattr(self._context, "pages", None):
            self._page = self._context.pages[0]
        else:
            self._page = self._context.new_page()

    def login(self, email: str | None = None, password: str | None = None) -> None:
        """Login to Leboncoin via homepage with manual handoff.

        Flow:
        1. Go to Leboncoin homepage
        2. If already authenticated, return immediately
        3. If login required, wait for user to complete login manually
        4. Save session after successful login

        This avoids bot detection by letting the user complete all
        captcha/2FA steps manually through the browser.

        Note: email and password parameters are ignored - manual login is required
        to avoid bot detection and handle captcha/2FA challenges.
        """
        _ = (email, password)  # Accepted for backwards compatibility, not used
        self.connect(clear_cookies=False)
        assert self._page is not None

        # Step 1: Go to homepage
        print("正在访问 Leboncoin 主页...")
        self._page.goto(self.login_config.home_url, wait_until="domcontentloaded")
        random_pause(1000, 2000)

        # Step 2: Check initial state
        initial_state = self._detect_page_login_state(self._page)
        if initial_state == "authenticated":
            print("✓ 已登录状态，无需重复登录")
            self._persist_storage_snapshot()
            return

        if initial_state == "manual_intervention_required":
            print("⚠️  检测到验证挑战（captcha/设备验证）")
            print("👉 请在打开的浏览器窗口中手动完成验证")
            print("📌 等待 120 秒或直到验证完成...")
            print()

            import time
            timeout_seconds = 120
            login_detected = False
            for remaining in range(timeout_seconds, 0, -1):
                print(f"\r剩余时间：{remaining}秒", end="", flush=True)
                time.sleep(1)
                # Check if page is still available
                try:
                    current_state = self._detect_page_login_state(self._page)
                    if current_state == "authenticated":
                        print("\n✓ 检测到登录成功")
                        login_detected = True
                        break
                except Exception:
                    # Page might have been closed or navigated
                    print("\n⚠️  页面已关闭或跳转")
                    login_detected = True  # Assume user completed manually
                    break
            else:
                print()

            # Try to verify state
            try:
                self._page.reload(wait_until="domcontentloaded", timeout=5000)
                final_state = self._detect_page_login_state(self._page)
                if final_state == "authenticated":
                    print("✓ 验证完成")
                    self._persist_storage_snapshot()
                    return
                elif login_detected:
                    # User might have completed login but state is unclear
                    print("✓ 假设您已完成验证，保存 session 并继续...")
                    self._persist_storage_snapshot()
                    return
                elif final_state == "manual_intervention_required":
                    # Still showing captcha, but let's try to continue anyway
                    print("⚠️  验证页面仍然存在，但会尝试继续执行...")
                    self._persist_storage_snapshot()
                    return
            except Exception as e:
                # Page was closed, assume user completed manually
                print(f"\n⚠️  无法检查页面状态：{e}")
                print("✓ 假设您已完成验证，保存 session 并继续...")
                self._persist_storage_snapshot()
                return

            # If we get here, try one more time to be lenient
            if login_detected:
                print("✓ 保存 session 并继续执行...")
                self._persist_storage_snapshot()
                return

            raise LeboncoinManualInterventionRequired(
                "Manual verification required. Complete it in the persistent profile."
            )

        # Step 3: Wait for user to complete login manually
        print("⚠️  未检测到登录状态")
        print("👉 请在打开的浏览器窗口中手动登录 Leboncoin")
        print("📌 等待 120 秒或直到登录完成...")
        print()

        import time
        timeout_seconds = 120
        login_detected = False
        for remaining in range(timeout_seconds, 0, -1):
            print(f"\r剩余时间：{remaining}秒", end="", flush=True)
            time.sleep(1)
            # Check if logged in
            try:
                current_state = self._detect_page_login_state(self._page)
                if current_state == "authenticated":
                    print("\n✓ 检测到登录成功")
                    login_detected = True
                    break
            except Exception:
                # Page might have been closed or navigated away
                print("\n⚠️  页面已关闭或跳转")
                break
        print()

        # Step 4: Verify login was completed
        print("正在检查登录状态...")
        try:
            self._page.reload(wait_until="domcontentloaded", timeout=5000)
            final_state = self._detect_page_login_state(self._page)

            if final_state == "authenticated" or login_detected:
                print("✓ 登录成功，保存 session...")
                self._persist_storage_snapshot()
                return

            if final_state == "manual_intervention_required":
                raise LeboncoinManualInterventionRequired(
                    "Leboncoin requires additional verification. "
                    "Complete it manually in the persistent profile and retry."
                )
        except Exception as e:
            # Page was closed or browser closed - assume user completed
            print(f"⚠️  无法检查页面状态：{e}")
            print("✓ 假设您已成功登录，继续执行...")
            self._persist_storage_snapshot()
            return

        raise LeboncoinLoginError(
            "Login was not completed successfully. Please retry."
        )

    def navigate_to_messages(self) -> str:
        """Navigate to the messages page using human-like flow.

        Flow:
        1. Go to Leboncoin homepage first (not directly to messages)
        2. Wait for user to complete login if needed (captcha/2FA)
        3. Find and click the messages entry point
        4. Wait for messages page to load
        5. Ensure we're on the message LIST page, not a detail page

        This avoids bot detection by mimicking natural user behavior.
        """
        self.connect(clear_cookies=False)  # Keep cookies for session persistence
        assert self._page is not None

        # Step 1: Go to homepage first
        print("正在访问 Leboncoin 主页...")
        self._page.goto(self.login_config.home_url, wait_until="domcontentloaded")
        random_pause(1000, 2000)  # Wait for page to load

        # Step 2: Check if already authenticated
        login_state = self._detect_page_login_state(self._page)
        if login_state == "requires_credentials":
            print("⚠️  未检测到登录状态")
            print("👉 请在打开的浏览器窗口中手动登录")
            print("📌 浏览器将保持打开 120 秒等待登录完成...")
            print()

            # Wait for user to complete login manually
            import time
            timeout_seconds = 120

            for remaining in range(timeout_seconds, 0, -1):
                print(f"\r剩余时间：{remaining}秒", end="", flush=True)
                time.sleep(1)

            print()

            # Reload and check state again
            print("正在检查登录状态...")
            self._page.reload(wait_until="domcontentloaded")
            login_state = self._detect_page_login_state(self._page)

            if login_state != "authenticated":
                raise LeboncoinManualInterventionRequired(
                    "Manual login was not completed. "
                    "Please complete login in the persistent profile and retry."
                )

            # Save session after successful login
            print("✓ 登录成功，保存 session...")
            self._persist_storage_snapshot()

        elif login_state == "manual_intervention_required":
            # Already logged in but showing verification page
            # Check if we can skip the wait
            print("⚠️  检测到验证页面，检查是否已登录...")
            # Try to navigate directly to messages with relaxed wait condition
            self._page.goto(self.login_config.inbox_url, wait_until="domcontentloaded", timeout=15000)
            self._page.wait_for_timeout(2000)  # Wait for JS to load
            nav_state, _ = self._wait_for_messages_navigation_state(timeout_ms=5000)
            if nav_state == "messages":
                print("✓ 已登录，跳过验证")
                return self._page.url
            # If still on verification, wait briefly then continue
            random_pause(1000, 2000)

        # Step 3: Find and click messages entry
        print("正在查找消息入口...")
        random_pause(500, 1000)

        messages_link_clicked = False
        for selector in DEFAULT_LOGIN_SELECTORS["messages_entry"]:
            locator = self._page.locator(selector).first
            try:
                if locator.count() > 0 and locator.is_visible():
                    print(f"✓ 找到消息入口：{selector}")
                    locator.click()
                    messages_link_clicked = True
                    break
            except Exception:
                continue

        if not messages_link_clicked:
            print("⚠️  未找到消息入口，尝试直接跳转...")
            self._page.goto(self.login_config.inbox_url, wait_until="domcontentloaded")
        else:
            random_pause(800, 1500)  # Wait for navigation after click

        # Step 4: Wait for messages page to load
        navigation_state, current_url = self._wait_for_messages_navigation_state(
            timeout_ms=self.login_config.login_timeout_ms
        )

        if navigation_state == "messages":
            print("✓ 已到达消息页面")
            # Step 5: Wait for dynamic content to load
            self._wait_for_message_list_to_load()
            return current_url

        if navigation_state == "manual_intervention_required":
            print("⚠️  检测到验证挑战（captcha/设备验证）")
            print("👉 请在打开的浏览器窗口中手动完成验证")
            print("📌 浏览器将保持打开 120 秒...")
            print()

            import time
            timeout_seconds = 120
            verification_completed = False

            for remaining in range(timeout_seconds, 0, -1):
                print(f"\r剩余时间：{remaining}秒", end="", flush=True)
                time.sleep(1)
                try:
                    nav_state, _ = self._wait_for_messages_navigation_state(timeout_ms=5000)
                    if nav_state == "messages":
                        print("\n✓ 检测到验证完成")
                        verification_completed = True
                        break
                except Exception:
                    print("\n⚠️  页面已关闭或跳转")
                    verification_completed = True
                    break
            else:
                print()

            print("正在检查页面状态...")
            try:
                self._page.reload(wait_until="domcontentloaded", timeout=5000)
                navigation_state, current_url = self._wait_for_messages_navigation_state(
                    timeout_ms=self.login_config.login_timeout_ms
                )

                if navigation_state == "messages":
                    print("✓ 验证完成，继续操作")
                    self._wait_for_message_list_to_load()
                    return current_url
                elif verification_completed:
                    print("⚠️  验证可能已完成，尝试继续操作...")
                    self._persist_storage_snapshot()
                    self._wait_for_message_list_to_load()
                    return current_url
                else:
                    print("⚠️  验证页面仍然存在，但会尝试继续执行...")
                    self._persist_storage_snapshot()
                    self._wait_for_message_list_to_load()
                    return current_url
            except Exception as e:
                print(f"⚠️  无法检查页面状态：{e}")
                print("✓ 假设您已完成验证，保存 session 并继续...")
                self._persist_storage_snapshot()
                self._wait_for_message_list_to_load()
                return current_url

        if navigation_state == "auth_required":
            raise LeboncoinLoginError(
                "Leboncoin redirected to authentication while opening messages. "
                "Complete login in the browser and retry."
            )

        raise LeboncoinManualInterventionRequired(
            "Leboncoin requires manual verification while opening messages. "
            "Complete the challenge in the persistent profile and retry."
        )

    def _wait_for_message_list_to_load(self, timeout_ms: int = 10000) -> None:
        """Wait for message list dynamic content to load.

        Leboncoin uses React/Next.js, so message list is loaded dynamically.
        This method waits for the list to be populated.

        Args:
            timeout_ms: Maximum time to wait in milliseconds
        """
        assert self._page is not None

        # Wait a bit for initial JS load
        self._page.wait_for_timeout(1000)

        # Try to detect if message list has loaded
        # Look for any element that might indicate messages are loaded
        elapsed_ms = 0
        step_ms = 500

        while elapsed_ms <= timeout_ms:
            # Check for potential message list indicators
            try:
                # Look for links to specific messages (indicates list is loaded)
                message_links = self._page.locator("a[href*='/messages/id/']").count()
                if message_links > 0:
                    print(f"✓ 消息列表已加载：{message_links} 条消息")
                    return

                # Also check for "no messages" state
                no_messages = self._page.locator("[class*='empty']").count()
                if no_messages > 0:
                    print("✓ 消息列表已加载（空列表）")
                    return

                # Check for any article or section elements (message items)
                articles = self._page.locator("article").count()
                if articles > 0:
                    print(f"✓ 消息列表已加载：{articles} 个元素")
                    return

            except Exception:
                pass

            self._page.wait_for_timeout(step_ms)
            elapsed_ms += step_ms

        print("⚠️  消息列表加载超时，但仍会继续执行...")

    def fetch_messages(
        self, only_unread: bool = True, limit: int | None = None
    ) -> list[SourceMessage]:
        if only_unread:
            return self.fetch_unread_messages(limit=limit)

        self.connect()
        self.navigate_to_messages()
        assert self._page is not None
        return self._extract_message_previews(
            self._page,
            only_unread=False,
            limit=limit,
        )

    def fetch_unread_messages(self, limit: int | None = None) -> list[SourceMessage]:
        self.connect()
        self.navigate_to_messages()
        assert self._page is not None
        return self._extract_message_previews(
            self._page,
            only_unread=True,
            limit=limit,
        )

    def open_message(self, message_id: str) -> str:
        normalized_message_id = (message_id or "").strip()
        if not normalized_message_id:
            raise ValueError("message_id must be a non-empty string.")

        self.connect()
        assert self._page is not None

        # Go directly to the message URL
        # Handle both formats: "id/xxx" or just the UUID
        if normalized_message_id.startswith("id/"):
            message_url = f"https://www.leboncoin.fr/messages/{normalized_message_id}"
        else:
            message_url = f"https://www.leboncoin.fr/messages/id/{normalized_message_id}"
        print(f"Opening message: {message_url}")
        self._page.goto(message_url, wait_until="domcontentloaded", timeout=30000)
        self._page.wait_for_timeout(3000)

        # Wait for message content to load
        return self._wait_for_opened_message_html(
            expected_message_id=normalized_message_id,
            timeout_ms=self.login_config.login_timeout_ms,
        )

    def parse_message(
        self,
        message: SourceMessage,
        *,
        listing_context: str | None = None,
        extraction_callable: Any | None = None,
    ) -> ParsedMessage:
        message_id = (getattr(message, "message_id", "") or "").strip()
        if not message_id:
            raise ValueError("message.message_id must be a non-empty string.")

        detail_html = self.open_message(message_id)
        parsed_html = parse_message_html(detail_html)

        preview_text = (getattr(message, "preview_text", None) or "").strip()
        body_text = self._first_non_empty(parsed_html.body_text, preview_text) or ""
        if not body_text:
            raise ValueError(
                f"Unable to parse message body for Leboncoin message '{message_id}'."
            )

        raw_payload = getattr(message, "raw_payload", None)
        normalized_raw_payload = raw_payload if isinstance(raw_payload, dict) else {}
        resolved_listing_context = self._first_non_empty(
            listing_context,
            str(normalized_raw_payload.get("listing_context", "")),
            str(normalized_raw_payload.get("property_listing", "")),
            str(normalized_raw_payload.get("parsed_property_listing", "")),
        )

        extraction_payload: dict[str, Any] = {}
        extraction_status = "skipped"
        extraction_error: str | None = None
        try:
            renter = extract_renter_info(
                body_text,
                listing_context=resolved_listing_context,
                extraction_callable=extraction_callable,
            )
            extraction_status = "ok"
            extraction_payload = {
                "name": renter.name,
                "age": renter.age,
                "gender": renter.gender,
                "work_school": renter.work_school,
                "guarantor": renter.guarantor,
                "move_in_date": renter.move_in_date,
                "rental_duration": renter.rental_duration,
            }
        except ExtractionError as exc:
            extraction_status = "failed"
            extraction_error = str(exc)

        metadata: dict[str, Any] = {
            "source": self.source_name,
            "sender": self._first_non_empty(parsed_html.sender, message.sender_name),
            "timestamp": self._first_non_empty(
                parsed_html.timestamp,
                self._coerce_optional_str(normalized_raw_payload.get("timestamp")),
            ),
            "raw_payload": normalized_raw_payload,
            "extraction_status": extraction_status,
            "extracted": extraction_payload,
        }
        if extraction_error:
            metadata["extraction_error"] = extraction_error

        payload = {
            "message_id": message_id,
            "thread_id": message.thread_id,
            "body_text": body_text,
            "metadata": metadata,
        }
        model_validate = getattr(ParsedMessage, "model_validate", None)
        if callable(model_validate):
            return cast(ParsedMessage, model_validate(payload))

        fallback_message: Any = ParsedMessage()
        for key, value in payload.items():
            setattr(fallback_message, key, value)
        return cast(ParsedMessage, fallback_message)

    def send_reply(self, message_id: str, reply_text: str) -> ReplyResult:
        normalized_message_id = (message_id or "").strip()
        if not normalized_message_id:
            raise ValueError("message_id must be a non-empty string.")

        normalized_reply_text = (reply_text or "").strip()
        if not normalized_reply_text:
            raise ValueError("reply_text must be a non-empty string.")

        try:
            self.open_message(normalized_message_id)
        except LeboncoinManualInterventionRequired as exc:
            return self._build_reply_result(
                success=False,
                details=(
                    "status=manual_intervention_required; "
                    "stage=open_message; message="
                    f"{exc}"
                ),
            )
        except LeboncoinLoginError as exc:
            return self._build_reply_result(
                success=False,
                details=f"status=auth_required; stage=open_message; message={exc}",
            )
        except Exception as exc:
            return self._build_reply_result(
                success=False,
                details=f"status=send_setup_failed; stage=open_message; message={exc}",
            )

        assert self._page is not None

        if self.detect_captcha(self._page):
            return self._build_reply_result(
                success=False,
                details=(
                    "status=manual_intervention_required; "
                    "stage=before_send; message=verification challenge detected"
                ),
            )

        composer = self._first_available_locator(
            self._page,
            DEFAULT_REPLY_COMPOSER_SELECTORS,
        )
        if composer is None:
            return self._build_reply_result(
                success=False,
                details=(
                    f"status=reply_input_not_found; message_id={normalized_message_id}"
                ),
            )

        try:
            random_pause(300, 700)  # Human-like delay before typing
            # Use typing delay for human-like input (only on real Playwright objects)
            try:
                composer.fill(normalized_reply_text, delay=35)
            except TypeError:
                # Fallback for stub/mock objects that don't support delay parameter
                composer.fill(normalized_reply_text)
        except Exception as exc:
            return self._build_reply_result(
                success=False,
                details=(
                    "status=reply_input_fill_failed; "
                    f"message_id={normalized_message_id}; message={exc}"
                ),
            )

        send_button = self._first_available_locator(
            self._page,
            DEFAULT_REPLY_SEND_BUTTON_SELECTORS,
        )
        if send_button is None:
            return self._build_reply_result(
                success=False,
                details=(
                    f"status=send_button_not_found; message_id={normalized_message_id}"
                ),
            )

        try:
            random_pause(200, 500)  # Human-like delay before clicking send
            send_button.click()
        except Exception as exc:
            return self._build_reply_result(
                success=False,
                details=(
                    "status=send_click_failed; "
                    f"message_id={normalized_message_id}; message={exc}"
                ),
            )

        send_state, external_reply_id = self._wait_for_reply_send_state(
            expected_reply_text=normalized_reply_text,
            timeout_ms=self.login_config.login_timeout_ms,
        )
        if send_state == "sent":
            return self._build_reply_result(
                success=True,
                external_reply_id=external_reply_id,
                details=(
                    "status=sent; mode=explicit_send; "
                    f"message_id={normalized_message_id}"
                ),
            )

        return self._build_reply_result(
            success=False,
            external_reply_id=external_reply_id,
            details=f"status={send_state}; mode=explicit_send; message_id={normalized_message_id}",
        )

    def _detect_page_login_state(self, page: Any) -> LoginState:
        page_url = ""
        page_html = ""

        page_url = getattr(page, "url", "") or ""
        try:
            page_html = page.content() or ""
        except Exception:
            page_html = ""

        snapshot_state = detect_login_state_from_snapshot(page_url, page_html)
        if snapshot_state in {
            "authenticated",
            "manual_intervention_required",
            "failed",
        }:
            return snapshot_state

        if self.detect_captcha(page):
            return "manual_intervention_required"
        if self._has_any_visible_selector(page, "logout_hint"):
            return "authenticated"
        if self._has_any_visible_selector(page, "login_form"):
            return "requires_credentials"
        if self._has_any_visible_selector(page, "error_banner"):
            return "failed"
        if self._has_any_visible_selector(
            page, "account_hint"
        ) and "/connexion" not in (page_url or ""):
            return "authenticated"
        return snapshot_state

    def detect_captcha(self, page: Any) -> bool:
        page_url = getattr(page, "url", "") or ""
        page_html = ""
        try:
            page_html = page.content() or ""
        except Exception:
            page_html = ""

        if detect_captcha(page_url, page_html):
            return True
        if self._has_any_visible_selector(page, "captcha_hint"):
            return True
        if self._has_any_visible_selector(page, "manual_check_hint"):
            return True
        return False

    def _fill_first_visible(self, selector_group: str, value: str) -> None:
        assert self._page is not None
        random_pause(300, 800)
        for selector in DEFAULT_LOGIN_SELECTORS[selector_group]:
            locator = self._page.locator(selector).first
            if locator.count() > 0:
                # Use typing delay for human-like input (only on real Playwright objects)
                try:
                    locator.fill(value, delay=35)
                except TypeError:
                    # Fallback for stub/mock objects that don't support delay parameter
                    locator.fill(value)
                return
        raise LeboncoinLoginError(
            f"Unable to find Leboncoin {selector_group.replace('_', ' ')} selector."
        )

    def _click_first_visible(self, selector_group: str) -> None:
        assert self._page is not None
        random_pause(200, 600)
        for selector in DEFAULT_LOGIN_SELECTORS[selector_group]:
            locator = self._page.locator(selector).first
            if locator.count() > 0:
                locator.click()
                return
        raise LeboncoinLoginError(
            f"Unable to find Leboncoin {selector_group.replace('_', ' ')} selector."
        )

    def _has_any_visible_selector(self, page: Any, selector_group: str) -> bool:
        for selector in DEFAULT_LOGIN_SELECTORS[selector_group]:
            locator = page.locator(selector).first
            try:
                if locator.count() > 0:
                    return True
            except Exception:
                continue
        return False

    def _extract_login_error_text(self) -> str:
        assert self._page is not None
        for selector in DEFAULT_LOGIN_SELECTORS["error_banner"]:
            locator = self._page.locator(selector).first
            if locator.count() == 0:
                continue
            try:
                text = (locator.inner_text() or "").strip()
            except Exception:
                text = ""
            if text:
                return f"Detected error message: {text}"
        return "No explicit Leboncoin error banner was found."

    def _wait_for_messages_navigation_state(
        self,
        *,
        timeout_ms: int,
    ) -> tuple[MessagesNavigationState, str]:
        assert self._page is not None
        elapsed_ms = 0
        step_ms = 300

        while elapsed_ms <= timeout_ms:
            current_url = getattr(self._page, "url", "") or ""
            page_html = ""
            try:
                page_html = self._page.content() or ""
            except Exception:
                page_html = ""

            state = detect_messages_navigation_state_from_snapshot(
                current_url, page_html
            )
            if state != "unknown":
                return state, current_url

            if self._has_any_visible_selector(self._page, "messages_hint") and any(
                marker in current_url.lower() for marker in MESSAGE_URL_MARKERS
            ):
                return "messages", current_url

            self._page.wait_for_timeout(step_ms)
            elapsed_ms += step_ms

        final_url = getattr(self._page, "url", "") or ""
        return "unknown", final_url

    def _persist_storage_snapshot(self) -> None:
        if self._context is None:
            return
        try:
            profile_dir = self.browser_manager.profile_dir
            profile_dir.mkdir(parents=True, exist_ok=True)
            snapshot_path = profile_dir / "session-state.json"
            self._context.storage_state(path=str(snapshot_path))
        except Exception:
            return

    def _extract_message_previews(
        self,
        page: Any,
        *,
        only_unread: bool,
        limit: int | None,
    ) -> list[SourceMessage]:
        if limit is not None and limit <= 0:
            return []

        # Gentle scroll to load messages like a human
        gentle_scroll(page, pixels=400, steps=4)
        random_pause(300, 600)

        items = self._locate_thread_items(page)
        if not items:
            return []

        previews: list[SourceMessage] = []
        seen_ids: set[str] = set()

        for item in items:
            is_unread = self._is_unread_item(item)
            if only_unread and not is_unread:
                continue

            sender = self._extract_item_text(item, "sender")
            timestamp = self._extract_item_timestamp(item)
            preview_text = self._extract_item_text(item, "preview_text")
            thread_id = self._extract_thread_id(item)
            message_id = self._extract_message_id(item, thread_id)

            if message_id in seen_ids:
                continue
            seen_ids.add(message_id)

            payload = {
                "message_id": message_id,
                "thread_id": thread_id,
                "sender_name": sender,
                "preview_text": preview_text,
                "raw_payload": {
                    "timestamp": timestamp,
                    "is_unread": is_unread,
                },
            }

            model_validate = getattr(SourceMessage, "model_validate", None)
            if callable(model_validate):
                previews.append(cast(SourceMessage, model_validate(payload)))
            else:
                fallback_message: Any = SourceMessage()
                for key, value in payload.items():
                    setattr(fallback_message, key, value)
                previews.append(cast(SourceMessage, fallback_message))

            if limit is not None and len(previews) >= limit:
                break

        return previews

    def _locate_message_item(self, items: list[Any], message_id: str) -> Any | None:
        target = message_id.strip().lower()
        for item in items:
            candidates = self._extract_item_candidate_ids(item)
            if any(candidate.lower() == target for candidate in candidates):
                return item
        return None

    def _extract_item_candidate_ids(self, item: Any) -> list[str]:
        candidates: list[str] = []

        for attribute_name in MESSAGE_ID_ATTRIBUTE_CANDIDATES:
            value = self._safe_get_attribute(item, attribute_name)
            if value:
                candidates.append(value)

        thread_id = self._extract_thread_id(item)
        if thread_id:
            candidates.append(thread_id)

        href = self._extract_thread_href(item)
        if href:
            href_thread_id = self._thread_id_from_href(href)
            if href_thread_id:
                candidates.append(href_thread_id)

        unique_candidates: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            normalized = candidate.strip()
            if not normalized:
                continue
            lowered = normalized.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            unique_candidates.append(normalized)
        return unique_candidates

    def _open_thread_item(self, item: Any) -> None:
        for selector in DEFAULT_MESSAGE_DETAIL_SELECTORS["thread_open_targets"]:
            locator = item.locator(selector).first
            try:
                if locator.count() <= 0:
                    continue
            except Exception:
                continue
            try:
                random_pause(200, 500)  # Human-like delay before clicking
                locator.click()
                return
            except Exception:
                continue

        try:
            random_pause(200, 500)
            item.click()
            return
        except Exception as exc:
            raise LeboncoinLoginError(
                "Unable to open Leboncoin thread from the selected message row."
            ) from exc

    def _wait_for_opened_message_html(
        self,
        *,
        expected_message_id: str,
        timeout_ms: int,
    ) -> str:
        assert self._page is not None

        elapsed_ms = 0
        step_ms = 300
        expected_marker = expected_message_id.lower()

        while elapsed_ms <= timeout_ms:
            html = self._extract_message_snapshot_html(self._page)
            normalized_html = html.lower()
            current_url = (getattr(self._page, "url", "") or "").lower()

            # Check if already on message detail page (URL contains message id)
            # If so, return HTML immediately without ANY checks (skip captcha to avoid false positives)
            if expected_marker and expected_marker in current_url:
                # Verify page looks like a message detail (has some content)
                if html.strip() and len(html) > 500:
                    print(f"✓ URL contains message ID, page loaded: {len(html)} chars")
                    return html

            has_detail_selector = self._has_any_selector(
                self._page,
                DEFAULT_MESSAGE_DETAIL_SELECTORS["detail_ready"],
            )
            if has_detail_selector and html.strip():
                print(f"✓ Message detail selector found: {len(html)} chars")
                return html

            # Only check for captcha if URL doesn't match expected message
            # This prevents false positives from legitimate "verification" text in messages
            if expected_marker not in current_url:
                if self.detect_captcha(self._page):
                    raise LeboncoinManualInterventionRequired(
                        "Leboncoin requires manual verification while opening message detail."
                    )

            if expected_marker and expected_marker in normalized_html:
                print(f"✓ Message ID found in HTML: {len(html)} chars")
                return html

            self._page.wait_for_timeout(step_ms)
            elapsed_ms += step_ms

        raise LeboncoinLoginError(
            f"Timed out while waiting for Leboncoin message '{expected_message_id}' detail content."
        )

    def _extract_message_snapshot_html(self, page: Any) -> str:
        snapshots: list[str] = []

        try:
            main_html = page.content() or ""
        except Exception:
            main_html = ""
        if main_html:
            snapshots.append(main_html)

        frames = getattr(page, "frames", []) or []
        for frame in frames:
            try:
                frame_html = frame.content() or ""
            except Exception:
                continue
            normalized_frame_html = frame_html.strip()
            if not normalized_frame_html:
                continue
            frame_url = (getattr(frame, "url", "") or "").strip()
            if frame_url:
                snapshots.append(f"<!-- frame:{frame_url} -->\n{normalized_frame_html}")
            else:
                snapshots.append(normalized_frame_html)

        return "\n".join(snapshots).strip()

    def _has_any_selector(self, page: Any, selectors: tuple[str, ...]) -> bool:
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                if locator.count() > 0:
                    return True
            except Exception:
                continue
        return False

    def _locate_thread_items(self, page: Any) -> list[Any]:
        """Locate message thread items in the inbox.

        Uses a multi-strategy approach:
        1. First try href-based selectors (most reliable for Leboncoin)
        2. Then try role-based selectors
        3. Finally try class-based selectors
        """
        # Priority 1: href-based selectors (most reliable)
        priority_selectors = [
            "a[href*='/messages/id/']",
            "a[href*='/messagerie/id/']",
        ]

        for selector in priority_selectors:
            locator = page.locator(selector)
            try:
                count = locator.count()
                if count > 0:
                    print(f"✓ 找到消息列表项 ({selector}): {count} 个")
                    return [locator.nth(index) for index in range(count)]
            except Exception:
                continue

        # Priority 2: Standard selectors from DEFAULT_INBOX_SELECTORS
        for selector in DEFAULT_INBOX_SELECTORS["thread_items"]:
            # Skip href selectors, already tried above
            if "href" in selector:
                continue

            locator = page.locator(selector)
            try:
                count = locator.count()
            except Exception:
                continue

            if count <= 0:
                continue

            # Verify these look like message items (have some text content)
            items = [locator.nth(index) for index in range(count)]
            if items:
                print(f"✓ 找到消息列表项 ({selector}): {count} 个")
                return items

        # Priority 3: Try to find any clickable links in the messages page
        fallback_selectors = [
            "main a[href*='/messages']",
            "[role='list'] a",
            "article a",
        ]

        for selector in fallback_selectors:
            locator = page.locator(selector)
            try:
                count = locator.count()
                if count > 0:
                    print(f"✓ 找到候选消息项 ({selector}): {count} 个")
                    return [locator.nth(index) for index in range(count)]
            except Exception:
                continue

        print("⚠️  未找到消息列表项")
        return []

    def _is_unread_item(self, item: Any) -> bool:
        for selector in DEFAULT_INBOX_SELECTORS["unread_markers"]:
            try:
                if item.locator(selector).count() > 0:
                    return True
            except Exception:
                continue

        class_attr = (self._safe_get_attribute(item, "class") or "").lower()
        if any(marker in class_attr for marker in UNREAD_CLASS_MARKERS):
            return True

        qa_id_attr = (self._safe_get_attribute(item, "data-qa-id") or "").lower()
        if "unread" in qa_id_attr or "non lu" in qa_id_attr:
            return True

        # Check for orange left border (Leboncoin's unread marker)
        style_attr = (self._safe_get_attribute(item, "style") or "").lower()
        if "border-left" in style_attr and "orange" in style_attr:
            return True

        # Check for background color indicating unread
        if "background-color" in style_attr and ("rgb(232" in style_attr or "rgb(242" in style_attr):
            return True

        return False

    def _extract_item_text(self, item: Any, selector_group: str) -> str | None:
        for selector in DEFAULT_INBOX_SELECTORS[selector_group]:
            try:
                text = self._safe_inner_text(item.locator(selector).first)
            except Exception:
                text = ""
            if text:
                return text
        return None

    def _extract_item_timestamp(self, item: Any) -> str | None:
        for selector in DEFAULT_INBOX_SELECTORS["timestamp"]:
            locator = item.locator(selector).first
            datetime_attr = self._safe_get_attribute(locator, "datetime")
            if datetime_attr:
                return datetime_attr
            text = self._safe_inner_text(locator)
            if text:
                return text
        return None

    def _extract_thread_id(self, item: Any) -> str | None:
        for attribute_name in THREAD_ID_ATTRIBUTE_CANDIDATES:
            value = self._safe_get_attribute(item, attribute_name)
            if value:
                return value

        href = self._extract_thread_href(item)
        if not href:
            return None
        return self._thread_id_from_href(href)

    def _extract_message_id(self, item: Any, thread_id: str | None) -> str:
        for attribute_name in MESSAGE_ID_ATTRIBUTE_CANDIDATES:
            value = self._safe_get_attribute(item, attribute_name)
            if value:
                return value

        if thread_id:
            return thread_id

        href = self._extract_thread_href(item)
        if href:
            href_thread_id = self._thread_id_from_href(href)
            if href_thread_id:
                return href_thread_id

        return f"row-{id(item)}"

    def _extract_thread_href(self, item: Any) -> str | None:
        for selector in DEFAULT_INBOX_SELECTORS["thread_link"]:
            href = self._safe_get_attribute(item.locator(selector).first, "href")
            if href:
                return href
        return None

    def _thread_id_from_href(self, href: str) -> str | None:
        parsed = urlparse(href)
        params = parse_qs(parsed.query)

        for key in ("conversationId", "conversation_id", "threadId", "thread_id", "id"):
            values = params.get(key)
            if values and values[0].strip():
                return values[0].strip()

        path_parts = [part for part in parsed.path.split("/") if part]
        if not path_parts:
            return None

        if path_parts[-1] in {"messages", "messagerie", "messaging"}:
            return None
        return path_parts[-1]

    def _safe_get_attribute(self, locator: Any, name: str) -> str | None:
        try:
            value = locator.get_attribute(name)
        except Exception:
            return None
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    def _safe_inner_text(self, locator: Any) -> str:
        try:
            text = locator.inner_text() or ""
        except Exception:
            return ""
        return " ".join(text.split())

    def _first_available_locator(
        self, page: Any, selectors: tuple[str, ...]
    ) -> Any | None:
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                if locator.count() > 0:
                    return locator
            except Exception:
                continue
        return None

    def _wait_for_reply_send_state(
        self,
        *,
        expected_reply_text: str,
        timeout_ms: int,
    ) -> tuple[str, str | None]:
        assert self._page is not None

        elapsed_ms = 0
        step_ms = 300
        normalized_reply_text = " ".join(expected_reply_text.lower().split())

        while elapsed_ms <= timeout_ms:
            if self.detect_captcha(self._page):
                return "manual_intervention_required", None

            current_html = self._extract_message_snapshot_html(self._page)
            normalized_html = current_html.lower()
            has_message_marker = self._has_any_selector(
                self._page,
                DEFAULT_REPLY_SENT_MARKER_SELECTORS,
            )

            if normalized_reply_text and (
                normalized_reply_text in normalized_html and has_message_marker
            ):
                return "sent", self._extract_latest_reply_id(self._page)

            self._page.wait_for_timeout(step_ms)
            elapsed_ms += step_ms

        return "send_unconfirmed", self._extract_latest_reply_id(self._page)

    def _extract_latest_reply_id(self, page: Any) -> str | None:
        for selector in DEFAULT_REPLY_SENT_MARKER_SELECTORS:
            locator = page.locator(selector)
            try:
                count = locator.count()
            except Exception:
                continue
            if count <= 0:
                continue

            try:
                candidate = locator.nth(count - 1)
            except Exception:
                candidate = locator.first

            for attribute_name in MESSAGE_ID_ATTRIBUTE_CANDIDATES:
                value = self._safe_get_attribute(candidate, attribute_name)
                if value:
                    return value
        return None

    def _build_reply_result(
        self,
        *,
        success: bool,
        external_reply_id: str | None = None,
        details: str | None = None,
    ) -> ReplyResult:
        payload = {
            "success": success,
            "external_reply_id": external_reply_id,
            "details": details,
        }
        model_validate = getattr(ReplyResult, "model_validate", None)
        if callable(model_validate):
            return cast(ReplyResult, model_validate(payload))

        fallback_result: Any = ReplyResult()
        for key, value in payload.items():
            setattr(fallback_result, key, value)
        return cast(ReplyResult, fallback_result)

    def _resolve_credentials(
        self, email: str | None, password: str | None
    ) -> tuple[str, str]:
        resolved_email = (email or "").strip() or self._read_setting("leboncoin_email")
        resolved_password = (password or "").strip() or self._read_setting(
            "leboncoin_password"
        )

        if not resolved_email:
            env_name = self.login_config.email_env_var
            resolved_email = (os.getenv(env_name) or "").strip()
        if not resolved_password:
            env_name = self.login_config.password_env_var
            resolved_password = (os.getenv(env_name) or "").strip()

        if not resolved_email or not resolved_password:
            raise LeboncoinLoginError(
                "Missing Leboncoin credentials. Provide email/password to login(), "
                "set leboncoin_email/leboncoin_password in settings.yaml, "
                "or export configured credential env vars."
            )
        return resolved_email, resolved_password

    def _build_login_config(self, settings: dict[str, str]) -> LeboncoinLoginConfig:
        defaults = self.DEFAULT_LOGIN_CONFIG
        timeout_text = settings.get("leboncoin_login_timeout_ms", "").strip()
        timeout_ms = defaults.login_timeout_ms
        if timeout_text:
            try:
                timeout_ms = max(1_000, int(timeout_text))
            except ValueError:
                timeout_ms = defaults.login_timeout_ms

        return LeboncoinLoginConfig(
            login_url=settings.get("leboncoin_login_url", defaults.login_url).strip()
            or defaults.login_url,
            inbox_url=settings.get("leboncoin_inbox_url", defaults.inbox_url).strip()
            or defaults.inbox_url,
            account_url=settings.get(
                "leboncoin_account_url", defaults.account_url
            ).strip()
            or defaults.account_url,
            home_url=settings.get(
                "leboncoin_home_url", defaults.home_url
            ).strip()
            or defaults.home_url,
            email_env_var=settings.get(
                "leboncoin_email_env", defaults.email_env_var
            ).strip()
            or defaults.email_env_var,
            password_env_var=settings.get(
                "leboncoin_password_env", defaults.password_env_var
            ).strip()
            or defaults.password_env_var,
            login_timeout_ms=timeout_ms,
        )

    def _resolve_profile_dir(self, skill_root: Path, settings: dict[str, str]) -> Path:
        configured = settings.get("browser_profile_path", "").strip()
        if not configured:
            return BrowserManager.DEFAULT_PROFILE_DIR
        profile_path = Path(configured)
        if not profile_path.is_absolute():
            profile_path = (skill_root / profile_path).resolve()
        return profile_path

    def _parse_yaml_bool(self, value: str) -> bool:
        """Parse YAML-style boolean string."""
        normalized = (value or "").strip().lower()
        if normalized in {"false", "0", "no", "off"}:
            return False
        return True

    def _read_setting(self, key: str) -> str:
        return self._settings.get(key, "").strip()

    def _load_settings(self, settings_path: Path) -> dict[str, str]:
        if not settings_path.exists():
            return {}
        lines = settings_path.read_text(encoding="utf-8").splitlines()
        parsed: dict[str, str] = {}
        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            if raw_line.startswith(" ") or raw_line.startswith("\t"):
                continue
            key, value = line.split(":", 1)
            key = key.strip()
            if not key:
                continue
            parsed[key] = value.strip().strip('"').strip("'")
        return parsed

    def _first_non_empty(self, *values: str | None) -> str | None:
        for value in values:
            normalized = (value or "").strip()
            if normalized:
                return normalized
        return None

    def _coerce_optional_str(self, value: Any) -> str | None:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None
