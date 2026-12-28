"""Batch outbound calling tests (SQLite + JSON Mongo, mocked Twilio client)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from src.api import app, reset_sessions
from src.db_postgres import (
    Customer,
    OutboundCallAttempt,
    TwilioCallSession,
    Visit,
    init_db,
    session_scope,
)
from src.seed import seed_all


@pytest.fixture(scope="module")
def client():
    init_db(reset=True)
    seed_all()
    reset_sessions()
    with TestClient(app) as test_client:
        yield test_client


def _reset_data() -> None:
    init_db(reset=True)
    seed_all()
    reset_sessions()


def _set_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACtest")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+10000000000")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test")


def _install_fake_twilio(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    calls: list[dict] = []

    class FakeCall:
        def __init__(self, sid: str):
            self.sid = sid
            self.status = "queued"

    class FakeCalls:
        def create(self, **kwargs):
            calls.append(kwargs)
            return FakeCall(f"CA-batch-{len(calls)}")

    class FakeClient:
        def __init__(self, account_sid, auth_token):
            self.calls = FakeCalls()

    monkeypatch.setattr("twilio.rest.Client", FakeClient)
    return calls


def test_batch_outbound_calls_skip_dnc_and_track_attempts(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    _reset_data()
    _set_env(monkeypatch)
    calls = _install_fake_twilio(monkeypatch)

    session = session_scope()
    try:
        session.get(Customer, "C004").do_not_call = True  # V004
        session.commit()
    finally:
        session.close()

    first = client.post("/twilio/calls/batch?max_attempts=2")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["max_attempts"] == 2
    assert body["called"] == 9
    assert body["skipped_do_not_call"] == 1
    by_visit = {r["visit_id"]: r for r in body["results"]}
    assert by_visit["V004"]["status"] == "skipped_do_not_call"
    assert by_visit["V001"]["status"] == "called"
    assert by_visit["V001"]["attempt_no"] == 1
    assert by_visit["V001"]["call_sid"] == "CA-batch-1"
    assert len(calls) == 9
    assert all(kwargs["to"] != "+919876500004" for kwargs in calls)

    session = session_scope()
    try:
        attempts = session.scalars(select(OutboundCallAttempt)).all()
        assert len(attempts) == 9
        assert {a.attempt_no for a in attempts} == {1}
        assert all(a.status == "initiated" for a in attempts)
        assert len(session.scalars(select(TwilioCallSession)).all()) == 9
    finally:
        session.close()

    second = client.post("/twilio/calls/batch?max_attempts=2")
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["called"] == 9
    called = [r for r in second_body["results"] if r["status"] == "called"]
    assert all(r["attempt_no"] == 2 for r in called)

    third = client.post("/twilio/calls/batch?max_attempts=2")
    assert third.status_code == 200, third.text
    third_body = third.json()
    assert third_body["called"] == 0
    assert third_body["retry_limit_reached"] == 9
    assert len(calls) == 18

    session = session_scope()
    try:
        attempts = session.scalars(select(OutboundCallAttempt)).all()
        assert len(attempts) == 18
    finally:
        session.close()


def test_batch_attempt_status_and_finished_visit_skipped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    _reset_data()
    _set_env(monkeypatch)
    calls = _install_fake_twilio(monkeypatch)

    first = client.post("/twilio/calls/batch")
    assert first.status_code == 200, first.text
    assert first.json()["max_attempts"] == 3
    by_visit = {r["visit_id"]: r for r in first.json()["results"]}
    call_sid = by_visit["V001"]["call_sid"]

    status = client.post("/twilio/voice/status?visit_id=V001", data={"CallSid": call_sid, "CallStatus": "no-answer"})
    assert status.status_code == 204

    session = session_scope()
    try:
        attempt = session.scalars(select(OutboundCallAttempt).where(OutboundCallAttempt.call_sid == call_sid)).one()
        assert attempt.status == "no-answer"
        assert session.get(Visit, "V001").status == "no_answer"
    finally:
        session.close()

    second = client.post("/twilio/calls/batch")
    assert second.status_code == 200, second.text
    second_by_visit = {r["visit_id"]: r for r in second.json()["results"]}
    assert "V001" not in second_by_visit
    assert second_by_visit["V002"]["attempt_no"] == 2
    assert len(calls) == 19  # 10 in batch 1, 9 in batch 2 (V001 was finished)


def test_single_outbound_call_uses_stored_phone_unless_to_phone_given(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    _reset_data()
    _set_env(monkeypatch)
    calls = _install_fake_twilio(monkeypatch)

    stored = client.post("/twilio/calls/V001")
    assert stored.status_code == 200, stored.text
    assert stored.json()["to"] == "+919876500001"
    assert calls[-1]["to"] == "+919876500001"

    override = client.post("/twilio/calls/V001", params={"to_phone": "+1555-123-4567"})
    assert override.status_code == 200, override.text
    assert override.json()["to"] == "+15551234567"
    assert calls[-1]["to"] == "+15551234567"

    for bad in ("", "abc"):
        response = client.post("/twilio/calls/V001", params={"to_phone": bad})
        assert response.status_code == 400, response.text
    assert len(calls) == 2

    session = session_scope()
    try:
        assert session.get(Customer, "C001").phone == "+91-9876500001"
    finally:
        session.close()


def test_batch_outbound_call_requires_twilio_settings(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "PUBLIC_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    response = client.post("/twilio/calls/batch")
    assert response.status_code == 503
    assert "Missing Twilio settings" in response.json()["detail"]
