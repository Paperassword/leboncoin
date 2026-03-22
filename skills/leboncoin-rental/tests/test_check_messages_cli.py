from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from leboncoin_rental import check_messages


class CheckMessagesCliTests(unittest.TestCase):
    def test_run_prints_briefing_output(self) -> None:
        service = Mock(return_value="CLI_BRIEFING")
        with patch(
            "leboncoin_rental.check_messages._resolve_briefing_callable",
            return_value=service,
        ) as mocked_service:
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = check_messages.run(
                    ["--limit", "2", "--listing-context", "studio lille"]
                )

        self.assertEqual(code, 0)
        self.assertEqual(buffer.getvalue().strip(), "CLI_BRIEFING")
        mocked_service.assert_called_once()
        service.assert_called_once_with(limit=2, listing_context="studio lille")

    def test_run_rejects_non_positive_limit(self) -> None:
        with self.assertRaises(SystemExit):
            check_messages.run(["--limit", "0"])

    def test_resolve_briefing_callable_recovers_when_project_root_missing(self) -> None:
        project_root = str(Path(check_messages.__file__).resolve().parents[1])
        original_sys_path = list(check_messages.sys.path)
        tracked_modules = {
            name: sys.modules.get(name)
            for name in (
                "src",
                "src.services",
                "src.services.briefing_service",
            )
        }

        try:
            for name in tracked_modules:
                sys.modules.pop(name, None)
            check_messages.sys.path[:] = []

            resolved = check_messages._resolve_briefing_callable()

            self.assertTrue(callable(resolved))
            self.assertIn(project_root, check_messages.sys.path)
        finally:
            check_messages.sys.path[:] = original_sys_path
            for name, module in tracked_modules.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module


if __name__ == "__main__":
    unittest.main()
