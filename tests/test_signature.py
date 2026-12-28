"""Twilio signature validation tests (valid signature, rejected request, missing token)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from src.api import app, reset_sessions
from src.db_postgres import TwilioCallSession, init_db, session_scope
from src.seed import seed_all

AUTH_TOKEN = "test-token"
PUBLIC_BASE = "https://example.test"


@pytest.fixture(scope="module")
def client():
    init_db(reset=True)
    seed_all()
    reset_sessions()
    with TestClient(app) as test_client:
        yield test_client


def _enable_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", AUTH_TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", PUBLIC_BASE)
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")


def _sign(path_and_query: str, params: dict[str, str]) -> str:
    return RequestValidator(AUTH_TOKEN).compute_signature(f"{PUBLIC_BASE}{path_and_query}", params)


def test_valid_twilio_signature_is_accepted(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _enable_validation(monkeypatch)
    voice_path = "/twilio/voice?visit_id=V001"
    voice_params = {"CallSid": "CA-sig-1", "From": "+919876500001"}

    voice = client.post(
        voice_path,
        data=voice_params,
        headers={"X-Twilio-Signature": _sign(voice_path, voice_params)},
    )
    assert voice.status_code == 200, voice.text
    assert "<Gather" in voice.text
    assert "Press 1 to confirm" in voice.text

    gather_path = "/twilio/voice/gather?visit_id=V001&turn=1"
    gather_params = {"CallSid": "CA-sig-1", "Digits": "1"}
    gather = client.post(
        gather_path,
        data=gather_params,
        headers={"X-Twilio-Signature": _sign(gather_path, gather_params)},
    )
    assert gather.status_code == 200, gather.text
    assert "appliance problem" in gather.text

    session = session_scope()
    try:
        row = session.get(TwilioCallSession, "CA-sig-1")
        assert row is not None
        assert row.phase == "detail"
    finally:
        session.close()


def test_invalid_twilio_signature_is_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    _enable_validation(monkeypatch)
    path = "/twilio/voice?visit_id=V003"
    params = {"CallSid": "CA-sig-bad-1", "From": "+919876500003"}

    bad = client.post(path, data=params, headers={"X-Twilio-Signature": "invalid-signature"})
    assert bad.status_code == 403
    assert bad.json()["detail"] == "Invalid Twilio signature"

    missing = client.post(path, data=params)
    assert missing.status_code == 403
    assert missing.json()["detail"] == "Invalid Twilio signature"

    # The rejected request must not create a call session.
    session = session_scope()
    try:
        assert session.get(TwilioCallSession, "CA-sig-bad-1") is None
    finally:
        session.close()


def test_signature_validation_requires_auth_token(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", PUBLIC_BASE)
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)

    response = client.post("/twilio/voice?visit_id=V005", data={"CallSid": "CA-sig-notoken-1"})
    assert response.status_code == 503
    assert "TWILIO_AUTH_TOKEN" in response.json()["detail"]
