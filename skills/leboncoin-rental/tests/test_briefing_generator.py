from __future__ import annotations

import unittest
from pathlib import Path
import importlib.util


_MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "briefing" / "generator.py"
_SPEC = importlib.util.spec_from_file_location("briefing_generator", _MODULE_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("Unable to load briefing generator module")
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
generate_message_briefing = _MODULE.generate_message_briefing


class BriefingGeneratorTests(unittest.TestCase):
    def test_generate_message_briefing_formats_populated_payload(self) -> None:
        briefing = generate_message_briefing(
            {
                "property_listing": "Studio Lille",
                "name": "Alice Martin",
                "age": "27",
                "gender": "femme",
                "work_school": "etudes",
                "guarantor": "visale",
                "move_in_date": "2026-09-01",
                "rental_duration": "12 mois",
            },
            raw_text=(
                "Bonjour, je m'appelle Alice Martin. J'ai 27 ans, etudiante, "
                "avec garant Visale."
            ),
        )

        self.assertEqual(
            briefing,
            "\n".join(
                [
                    "消息简报",
                    "- 房源: Studio Lille",
                    "- 姓名: Alice Martin",
                    "- 年龄: 27岁",
                    "- 性别: 女 (femme)",
                    "- 工作/学业: 在读/学生 (etudes)",
                    "- 担保: Visale担保 (visale)",
                    "- 入住时间: 2026-09-01",
                    "- 租期: 12个月 (12 mois)",
                    (
                        "- 原始消息: Bonjour, je m'appelle Alice Martin. J'ai 27 ans, "
                        "etudiante, avec garant Visale."
                    ),
                ]
            ),
        )

    def test_generate_message_briefing_handles_sparse_payload(self) -> None:
        briefing = generate_message_briefing(
            {
                "property_listing": "not mentioned",
                "name": "",
                "age": None,
                "gender": "unknown",
                "work_school": "not mentioned",
                "guarantor": "not mentioned",
                "move_in_date": "not mentioned",
                "rental_duration": "unknown",
            },
            raw_text="   ",
        )

        self.assertEqual(
            briefing,
            "\n".join(
                [
                    "消息简报",
                    "- 房源: 未提及",
                    "- 姓名: 未提及",
                    "- 年龄: 未提及",
                    "- 性别: 未知",
                    "- 工作/学业: 未提及",
                    "- 担保: 未提及",
                    "- 入住时间: 未提及",
                    "- 租期: 未知",
                    "- 原始消息: （空）",
                ]
            ),
        )


if __name__ == "__main__":
    unittest.main()
