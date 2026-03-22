from __future__ import annotations

import unittest

from src.sources.leboncoin import (
    LeboncoinSource,
    detect_captcha,
    detect_login_state_from_snapshot,
    detect_messages_navigation_state_from_snapshot,
)


class LoginStateDetectionTests(unittest.TestCase):
    def test_default_inbox_url_points_to_messages_path(self) -> None:
        self.assertEqual(
            LeboncoinSource.DEFAULT_LOGIN_CONFIG.inbox_url,
            "https://www.leboncoin.fr/messages",
        )

    def test_default_login_url_points_to_auth_domain(self) -> None:
        self.assertEqual(
            LeboncoinSource.DEFAULT_LOGIN_CONFIG.login_url,
            "https://auth.leboncoin.fr/login",
        )

    def test_authenticated_detected_from_inbox_url(self) -> None:
        state = detect_login_state_from_snapshot(
            "https://www.leboncoin.fr/messaging",
            "<html><body><a href='/compte/deconnexion'>logout</a></body></html>",
        )
        self.assertEqual(state, "authenticated")

    def test_authenticated_detected_from_messages_url(self) -> None:
        state = detect_login_state_from_snapshot(
            "https://www.leboncoin.fr/messages",
            "<html><body><a href='/compte/deconnexion'>logout</a></body></html>",
        )
        self.assertEqual(state, "authenticated")

    def test_requires_credentials_detected_from_login_form_markup(self) -> None:
        state = detect_login_state_from_snapshot(
            "https://www.leboncoin.fr/compte/connexion",
            "<html><body><form><input type='password' /></form></body></html>",
        )
        self.assertEqual(state, "requires_credentials")

    def test_requires_credentials_detected_from_auth_login_url(self) -> None:
        state = detect_login_state_from_snapshot(
            "https://auth.leboncoin.fr/login?redirect=%2Fmessaging",
            "<html><body><main>Connexion</main></body></html>",
        )
        self.assertEqual(state, "requires_credentials")

    def test_failed_detected_from_error_text(self) -> None:
        state = detect_login_state_from_snapshot(
            "https://www.leboncoin.fr/compte/connexion",
            "<div role='alert'>Identifiants incorrects</div>",
        )
        self.assertEqual(state, "failed")

    def test_manual_intervention_required_detected_from_captcha_marker(self) -> None:
        state = detect_login_state_from_snapshot(
            "https://www.leboncoin.fr/compte/connexion",
            "<div>captcha required</div>",
        )
        self.assertEqual(state, "manual_intervention_required")

    def test_manual_intervention_required_detected_from_device_verification(
        self,
    ) -> None:
        state = detect_login_state_from_snapshot(
            "https://auth.leboncoin.fr/login?redirect=%2Fmessaging",
            "<h1>Vérification de l'appareil</h1>",
        )
        self.assertEqual(state, "manual_intervention_required")

    def test_detect_captcha_matches_datadome_and_unusual_traffic_markers(self) -> None:
        self.assertTrue(
            detect_captcha(
                "https://auth.leboncoin.fr/login",
                "<html><body>Protected by DataDome: unusual traffic detected</body></html>",
            )
        )

    def test_detect_captcha_matches_human_verification_marker(self) -> None:
        self.assertTrue(
            detect_captcha(
                "https://auth.leboncoin.fr/login",
                "<div>Please verify you are human to continue.</div>",
            )
        )


class _StubLocator:
    def __init__(self, present: bool) -> None:
        self.first = self
        self._present = present

    def count(self) -> int:
        return 1 if self._present else 0


class _StubPage:
    def __init__(
        self, *, url: str, html: str, selectors: set[str] | None = None
    ) -> None:
        self.url = url
        self._html = html
        self._selectors = selectors or set()

    def content(self) -> str:
        return self._html

    def locator(self, selector: str) -> _StubLocator:
        return _StubLocator(selector in self._selectors)


class CaptchaDetectionMethodTests(unittest.TestCase):
    def test_source_detect_captcha_uses_selector_hints_offline(self) -> None:
        source = LeboncoinSource()
        page = _StubPage(
            url="https://auth.leboncoin.fr/login",
            html="<html><body>login page</body></html>",
            selectors={"input[autocomplete='one-time-code']"},
        )

        self.assertTrue(source.detect_captcha(page))


class MessagesNavigationStateDetectionTests(unittest.TestCase):
    def test_messages_state_detected_from_messages_url(self) -> None:
        state = detect_messages_navigation_state_from_snapshot(
            "https://www.leboncoin.fr/messages",
            "<main><h1>Messages</h1></main>",
        )
        self.assertEqual(state, "messages")

    def test_auth_required_detected_from_auth_login_redirect(self) -> None:
        state = detect_messages_navigation_state_from_snapshot(
            "https://auth.leboncoin.fr/login?from_to=https://www.leboncoin.fr/messages",
            "<main>Connexion</main>",
        )
        self.assertEqual(state, "auth_required")

    def test_manual_intervention_detected_from_device_verification_challenge(
        self,
    ) -> None:
        state = detect_messages_navigation_state_from_snapshot(
            "https://auth.leboncoin.fr/login?from_to=https://www.leboncoin.fr/messages",
            "<h1>Verification de l'appareil</h1><input name='otp' />",
        )
        self.assertEqual(state, "manual_intervention_required")

    def test_unknown_when_authenticated_but_not_on_messages_page(self) -> None:
        state = detect_messages_navigation_state_from_snapshot(
            "https://www.leboncoin.fr/compte",
            "<html><body><a href='/compte/deconnexion'>logout</a></body></html>",
        )
        self.assertEqual(state, "unknown")


if __name__ == "__main__":
    unittest.main()
