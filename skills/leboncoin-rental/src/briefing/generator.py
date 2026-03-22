from __future__ import annotations

from typing import Any, Mapping

MISSING_MARKERS = {"", "not mentioned", "n/a", "none", "null", "missing"}
UNKNOWN_MARKERS = {"unknown", "unk", "not sure", "unsure"}

FIELD_ORDER: tuple[tuple[str, str], ...] = (
    ("property_listing", "房源"),
    ("name", "姓名"),
    ("age", "年龄"),
    ("gender", "性别"),
    ("work_school", "工作/学业"),
    ("guarantor", "担保"),
    ("move_in_date", "入住时间"),
    ("rental_duration", "租期"),
)

_GENDER_LABELS = {
    "femme": "女",
    "female": "女",
    "woman": "女",
    "homme": "男",
    "male": "男",
    "man": "男",
}

_WORK_SCHOOL_LABELS = {
    "etudes": "在读/学生",
    "etude": "在读/学生",
    "emploi": "在职",
}

_GUARANTOR_LABELS = {
    "visale": "Visale担保",
    "garant": "有担保人",
    "sans_garant": "无担保人",
}

_UNIT_REWRITE = {
    "mois": "个月",
    "an": "年",
    "ans": "年",
}


def generate_message_briefing(
    extracted: Mapping[str, Any],
    *,
    raw_text: str | None = None,
) -> str:
    lines: list[str] = ["消息简报"]

    for key, label in FIELD_ORDER:
        value = _as_text(extracted.get(key))
        rendered = _render_field(key, value)
        lines.append(f"- {label}: {rendered}")

    raw_preview = _render_raw_context(raw_text)
    if raw_preview is not None:
        lines.append(f"- 原始消息: {raw_preview}")

    return "\n".join(lines)


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _render_field(field_key: str, raw_value: str) -> str:
    status = _value_status(raw_value)
    if status == "missing":
        return "未提及"
    if status == "unknown":
        return "未知"

    if field_key == "age":
        return _render_age(raw_value)
    if field_key == "gender":
        return _render_with_context(raw_value, _GENDER_LABELS)
    if field_key == "work_school":
        return _render_with_context(raw_value, _WORK_SCHOOL_LABELS)
    if field_key == "guarantor":
        return _render_with_context(raw_value, _GUARANTOR_LABELS)
    if field_key == "rental_duration":
        return _render_duration(raw_value)
    return raw_value


def _value_status(value: str) -> str:
    normalized = value.strip().lower()
    if normalized in MISSING_MARKERS:
        return "missing"
    if normalized in UNKNOWN_MARKERS:
        return "unknown"
    return "present"


def _render_age(value: str) -> str:
    compact = value.strip().lower().replace(" ", "")
    if compact.isdigit():
        return f"{int(compact)}岁"
    return value


def _render_with_context(value: str, dictionary: Mapping[str, str]) -> str:
    normalized = value.strip().lower()
    zh_value = dictionary.get(normalized)
    if zh_value is None:
        return value
    return f"{zh_value} ({value})"


def _render_duration(value: str) -> str:
    parts = value.strip().split()
    if len(parts) == 2 and parts[0].isdigit():
        unit = _UNIT_REWRITE.get(parts[1].lower())
        if unit is not None:
            return f"{int(parts[0])}{unit} ({value})"
    return value


def _render_raw_context(raw_text: str | None) -> str | None:
    if raw_text is None:
        return None
    compact = " ".join(raw_text.split())
    if not compact:
        return "（空）"
    if len(compact) <= 180:
        return compact
    return f"{compact[:180].rstrip()}..."
