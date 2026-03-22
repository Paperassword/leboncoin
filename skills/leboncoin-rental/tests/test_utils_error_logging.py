from __future__ import annotations

import io
import logging
import unittest

from src.utils.errors import (
    AppError,
    as_app_error,
    build_api_error_payload,
    serialize_exception,
)
from src.utils.logging import log_event, log_exception
from src.utils.redaction import REDACTED, redact_data


class RedactionTests(unittest.TestCase):
    def test_redact_data_masks_sensitive_fields_recursively(self) -> None:
        payload = {
            "authorization": "Bearer top-secret-token",
            "nested": {
                "api_key": "abcd",
                "safe": "value",
            },
            "items": [
                {"password": "123456"},
                {"label": "ok"},
            ],
        }

        redacted = redact_data(payload)

        self.assertEqual(redacted["authorization"], REDACTED)
        self.assertEqual(redacted["nested"]["api_key"], REDACTED)
        self.assertEqual(redacted["nested"]["safe"], "value")
        self.assertEqual(redacted["items"][0]["password"], REDACTED)
        self.assertEqual(redacted["items"][1]["label"], "ok")

    def test_build_api_error_payload_redacts_details_when_requested(self) -> None:
        payload = build_api_error_payload(
            message="boom",
            code="internal_error",
            details={"token": "abc", "reason": "failed"},
            redact_details=True,
        )

        self.assertEqual(payload["message"], "boom")
        self.assertEqual(payload["code"], "internal_error")
        self.assertEqual(payload["details"]["token"], REDACTED)
        self.assertEqual(payload["details"]["reason"], "failed")

    def test_redact_data_masks_cookie_style_string_values(self) -> None:
        payload = {
            "headers": {
                "cookie": "sessionid=abc123; csrftoken=xyz987",
            },
            "metadata": "password=supersecret",
        }

        redacted = redact_data(payload)

        self.assertEqual(redacted["headers"]["cookie"], REDACTED)
        self.assertEqual(redacted["metadata"], REDACTED)


class ErrorSerializationTests(unittest.TestCase):
    def test_serialize_exception_supports_app_error_shape(self) -> None:
        serialized = serialize_exception(
            AppError(
                message="cannot send reply",
                code="send_failed",
                status_code=502,
                details={"token": "should-hide", "stage": "send_reply"},
            )
        )

        self.assertEqual(serialized["type"], "AppError")
        self.assertEqual(serialized["code"], "send_failed")
        self.assertEqual(serialized["status_code"], 502)
        self.assertEqual(serialized["details"]["token"], REDACTED)
        self.assertEqual(serialized["details"]["stage"], "send_reply")

    def test_serialize_exception_includes_cause_and_redacts_message(self) -> None:
        try:
            raise ValueError("password=raw-secret")
        except ValueError as cause:
            try:
                raise RuntimeError("token leaked") from cause
            except RuntimeError as exc:
                serialized = serialize_exception(exc)

        self.assertEqual(serialized["message"], REDACTED)
        self.assertEqual(serialized["cause"]["type"], "ValueError")
        self.assertEqual(serialized["cause"]["message"], REDACTED)

    def test_as_app_error_wraps_non_app_exceptions(self) -> None:
        wrapped = as_app_error(ValueError("bad input"), default_code="invalid_request")
        self.assertIsInstance(wrapped, AppError)
        self.assertEqual(wrapped.code, "invalid_request")
        self.assertEqual(wrapped.status_code, 500)
        self.assertEqual(str(wrapped), "bad input")


class LoggingTests(unittest.TestCase):
    def test_log_exception_outputs_redacted_context(self) -> None:
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("tests.utils.error_logging")
        logger.handlers = [handler]
        logger.setLevel(logging.ERROR)
        logger.propagate = False

        try:
            raise RuntimeError("failure")
        except RuntimeError as exc:
            log_exception(
                logger,
                message="request failed",
                exc=exc,
                context={"authorization": "Bearer should-not-leak", "path": "/api"},
            )

        log_output = stream.getvalue()
        self.assertIn("request failed", log_output)
        self.assertIn(REDACTED, log_output)
        self.assertNotIn("should-not-leak", log_output)

    def test_log_event_outputs_redacted_context(self) -> None:
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("tests.utils.error_logging.event")
        logger.handlers = [handler]
        logger.setLevel(logging.INFO)
        logger.propagate = False

        log_event(
            logger,
            message="source polling",
            context={"cookie": "sessionid=abc", "path": "/messages"},
        )

        log_output = stream.getvalue()
        self.assertIn("source polling", log_output)
        self.assertIn(REDACTED, log_output)
        self.assertNotIn("sessionid=abc", log_output)


if __name__ == "__main__":
    unittest.main()
