"""Twilio telephony helpers: environment settings, outbound calls and signature checks."""
from __future__ import annotations

import os
import re
from urllib.parse import quote


def _env(name: str) -> str | None:
    value = os.getenv(name)
    if value and value.strip():
        return value.strip()
    return None


def twilio_account_sid() -> str | None:
    return _env("TWILIO_ACCOUNT_SID")


def twilio_auth_token() -> str | None:
    return _env("TWILIO_AUTH_TOKEN")


def twilio_from_number() -> str | None:
    return _env("TWILIO_FROM_NUMBER")


def signature_validation_enabled() -> bool:
    return (_env("TWILIO_VALIDATE_SIGNATURE") or "").lower() in ("1", "true", "yes", "on")


def public_base_url() -> str:
    return (_env("PUBLIC_BASE_URL") or "http://127.0.0.1:8000").rstrip("/")


def normalize_phone(number: str) -> str:
    digits = re.sub(r"\D", "", number or "")
    return f"+{digits}" if digits else ""


def build_public_url(path: str, visit_id: str | None = None) -> str:
    url = f"{public_base_url()}{path}"
    if visit_id:
        url += f"?visit_id={quote(visit_id)}"
    return url


def missing_settings(require_from: bool = True) -> list[str]:
    required = {
        "TWILIO_ACCOUNT_SID": twilio_account_sid(),
        "TWILIO_AUTH_TOKEN": twilio_auth_token(),
        "PUBLIC_BASE_URL": _env("PUBLIC_BASE_URL"),
    }
    if require_from:
        required["TWILIO_FROM_NUMBER"] = twilio_from_number()
    return [name for name, value in required.items() if not value]


def twilio_configured() -> bool:
    return not missing_settings(require_from=True)


def start_outbound_call(to_phone: str, visit_id: str) -> dict[str, str | None]:
    """Place one outbound Twilio Voice call that answers with our webhook."""
    missing = missing_settings(require_from=True)
    if missing:
        raise RuntimeError("Missing Twilio settings: " + ", ".join(missing))

    from twilio.rest import Client

    client = Client(twilio_account_sid(), twilio_auth_token())
    voice_url = build_public_url("/twilio/voice", visit_id)
    status_url = build_public_url("/twilio/voice/status", visit_id)
    call = client.calls.create(
        to=normalize_phone(to_phone),
        from_=normalize_phone(twilio_from_number() or ""),
        url=voice_url,
        method="POST",
        status_callback=status_url,
        status_callback_method="POST",
        status_callback_event=["initiated", "ringing", "answered", "completed"],
    )
    return {
        "call_sid": call.sid,
        "status": call.status,
        "to": normalize_phone(to_phone),
        "from": normalize_phone(twilio_from_number() or ""),
        "visit_id": visit_id,
        "voice_url": voice_url,
        "status_callback": status_url,
    }


def validate_twilio_signature(url: str, params: dict[str, str], signature: str, auth_token: str) -> bool:
    if not signature or not auth_token:
        return False
    from twilio.request_validator import RequestValidator

    return bool(RequestValidator(auth_token).validate(url, params, signature))
