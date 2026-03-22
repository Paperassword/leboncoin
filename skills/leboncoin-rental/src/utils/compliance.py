from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import NoReturn

LEGAL_ACK_VERSION = "2026-03-leboncoin-automation-risk-v1"
DEFAULT_ACK_RELATIVE_PATH = Path("data") / "legal-acknowledgement.json"


@dataclass(frozen=True)
class ComplianceAcknowledgement:
    accepted: bool
    accepted_at: str | None
    version: str | None
    accepted_by: str | None
    source: str | None


@dataclass(frozen=True)
class ComplianceStatus:
    state: ComplianceAcknowledgement
    state_path: Path
    required_version: str
    is_acknowledged: bool
    reason: str | None


class ComplianceAcknowledgementRequiredError(RuntimeError):
    pass


def get_legal_disclaimer_text() -> str:
    return "\n".join(
        [
            "Legal and compliance notice:",
            "- This project is only for compliant assistance on your own Leboncoin account.",
            "- You must read and follow Leboncoin Terms of Service and anti-automation rules.",
            "- Automation can trigger account restrictions, blocks, suspension, or legal risk.",
            "- Captcha/2FA/device verification must be completed manually. No bypass is allowed.",
            "- Do not use this project for spam, abusive outreach, scraping at scale, or illegal activity.",
            "- You are responsible for your account and legal consequences.",
        ]
    )


def load_legal_acknowledgement(
    *,
    ack_state_path: str | Path | None = None,
) -> ComplianceAcknowledgement:
    state_path = _resolve_ack_state_path(ack_state_path)
    if not state_path.exists():
        return ComplianceAcknowledgement(
            accepted=False,
            accepted_at=None,
            version=None,
            accepted_by=None,
            source=None,
        )

    try:
        payload = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return ComplianceAcknowledgement(
            accepted=False,
            accepted_at=None,
            version=None,
            accepted_by=None,
            source="invalid_state_file",
        )

    accepted = bool(payload.get("accepted", False))
    version = (
        payload.get("version") if isinstance(payload.get("version"), str) else None
    )
    accepted_at = (
        payload.get("accepted_at")
        if isinstance(payload.get("accepted_at"), str)
        else None
    )
    accepted_by = (
        payload.get("accepted_by")
        if isinstance(payload.get("accepted_by"), str)
        else None
    )
    source = payload.get("source") if isinstance(payload.get("source"), str) else None

    return ComplianceAcknowledgement(
        accepted=accepted,
        accepted_at=accepted_at,
        version=version,
        accepted_by=accepted_by,
        source=source,
    )


def has_legal_acknowledgement(
    *,
    ack_state_path: str | Path | None = None,
    required_version: str = LEGAL_ACK_VERSION,
) -> bool:
    state = load_legal_acknowledgement(ack_state_path=ack_state_path)
    return state.accepted and state.version == required_version


def check_legal_compliance_status(
    *,
    ack_state_path: str | Path | None = None,
    required_version: str = LEGAL_ACK_VERSION,
) -> ComplianceStatus:
    state_path = _resolve_ack_state_path(ack_state_path)
    state = load_legal_acknowledgement(ack_state_path=state_path)

    reason = None
    is_acknowledged = state.accepted and state.version == required_version
    if not is_acknowledged:
        if not state_path.exists():
            reason = "first_run"
        elif state.source == "invalid_state_file":
            reason = "invalid_state_file"
        else:
            reason = "stale_or_invalid_state"

    return ComplianceStatus(
        state=state,
        state_path=state_path,
        required_version=required_version,
        is_acknowledged=is_acknowledged,
        reason=reason,
    )


def acknowledge_legal_disclaimer(
    *,
    ack_state_path: str | Path | None = None,
    accepted: bool = False,
    accepted_by: str = "user",
    source: str = "explicit",
    version: str = LEGAL_ACK_VERSION,
) -> Path:
    if not accepted:
        raise ValueError("Explicit acknowledgement required: pass accepted=True")

    state_path = _resolve_ack_state_path(ack_state_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "accepted": True,
        "accepted_at": datetime.now(timezone.utc).isoformat(),
        "version": version,
        "accepted_by": accepted_by,
        "source": source,
    }
    state_path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return state_path


def ensure_legal_acknowledgement(
    *,
    ack_state_path: str | Path | None = None,
    require_explicit_check: bool = False,
    required_version: str = LEGAL_ACK_VERSION,
) -> ComplianceAcknowledgement:
    status = check_legal_compliance_status(
        ack_state_path=ack_state_path,
        required_version=required_version,
    )
    if status.is_acknowledged:
        return status.state

    reason = (
        "explicit_check" if require_explicit_check else status.reason or "first_run"
    )

    _raise_acknowledgement_required(
        state_path=status.state_path,
        required_version=required_version,
        reason=reason,
    )


def _raise_acknowledgement_required(
    *,
    state_path: Path,
    required_version: str,
    reason: str,
) -> NoReturn:
    raise ComplianceAcknowledgementRequiredError(
        "\n".join(
            [
                get_legal_disclaimer_text(),
                "",
                "Acknowledgement required before automation actions.",
                f"Reason: {reason}",
                f"Expected version: {required_version}",
                f"State file: {state_path}",
                "Call acknowledge_legal_disclaimer(...) after explicit user consent.",
            ]
        )
    )


def _resolve_ack_state_path(value: str | Path | None) -> Path:
    if value is not None:
        return Path(value)

    skill_root = Path(__file__).resolve().parents[2]
    return (skill_root / DEFAULT_ACK_RELATIVE_PATH).resolve()
