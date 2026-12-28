"""FastAPI + Twilio webhook flow tests (SQLite + JSON Mongo fallback)."""
from __future__ import annotations

import html
import json
import re
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from src.api import app, reset_sessions
from src.db_mongo import DECISION_LOGS, TRANSCRIPTS, MongoStore
from src.db_postgres import CallResponse, FinalSchedule, TwilioCallSession, Visit, init_db, session_scope
from src.seed import seed_all


@pytest.fixture(scope="module")
def client():
    init_db(reset=True)
    seed_all()
    reset_sessions()
    with TestClient(app) as test_client:
        yield test_client


def _post(client: TestClient, path: str, data: dict[str, str]):
    response = client.post(path, data=data)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/xml")
    return response


def test_health(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "database" in body


def test_voice_confirm_flow_schedules_visit(client: TestClient):
    voice = _post(
        client,
        "/twilio/voice?visit_id=V010",
        {"CallSid": "CA-confirm-1", "From": "+919876500010", "To": "+10000000000"},
    )
    assert "Press 1 to confirm" in voice.text
    assert "<Gather" in voice.text

    menu = _post(
        client,
        "/twilio/voice/gather?visit_id=V010",
        {"CallSid": "CA-confirm-1", "Digits": "1"},
    )
    assert "appliance problem" in menu.text
    assert "<Gather" in menu.text

    details = _post(
        client,
        "/twilio/voice/gather?visit_id=V010",
        {
            "CallSid": "CA-confirm-1",
            "SpeechResult": "The microwave oven isn't heating food. Landmark: near the community gate. Preferably around 5 pm.",
        },
    )
    assert "Your visit is confirmed" in details.text
    assert "<Hangup" in details.text
    assert "<Gather" not in details.text

    session = session_scope()
    try:
        assert session.get(Visit, "V010").status == "confirmed"
        rows = session.scalars(select(FinalSchedule).where(FinalSchedule.visit_id == "V010")).all()
        assert len(rows) == 1
        assert rows[0].slot_id == "S4"
        assert rows[0].technician_id == "T02"
    finally:
        session.close()

    docs = MongoStore().find(TRANSCRIPTS, {"visit_id": "V010", "test_case": "twilio"})
    assert docs
    assert docs[-1]["final_status"] == "scheduled"
    assert docs[-1]["extracted_json"]["preferred_slot"] == "S4"
    assert docs[-1]["transcript"]


def test_multi_turn_detail_collects_missing_fields(client: TestClient):
    _post(client, "/twilio/voice?visit_id=V003", {"CallSid": "CA-detail-1"})
    _post(client, "/twilio/voice/gather?visit_id=V003", {"CallSid": "CA-detail-1", "Digits": "1"})
    first = _post(
        client,
        "/twilio/voice/gather?visit_id=V003",
        {"CallSid": "CA-detail-1", "SpeechResult": "The AC is not cooling."},
    )
    assert "Could you also share" in first.text
    assert "<Gather" in first.text

    second = _post(
        client,
        "/twilio/voice/gather?visit_id=V003",
        {
            "CallSid": "CA-detail-1",
            "SpeechResult": "Landmark is near the community gate. Preferably around 3 pm.",
        },
    )
    assert "Your visit is confirmed" in second.text
    assert "<Hangup" in second.text

    session = session_scope()
    try:
        assert session.get(Visit, "V003").status == "confirmed"
        row = session.scalars(select(FinalSchedule).where(FinalSchedule.visit_id == "V003")).one()
        assert row.slot_id == "S3"
    finally:
        session.close()


def test_invalid_keys_saved_and_handed_off(client: TestClient):
    _post(client, "/twilio/voice?visit_id=V001", {"CallSid": "CA-invalid-1"})
    first = _post(
        client,
        "/twilio/voice/gather?visit_id=V001",
        {"CallSid": "CA-invalid-1", "Digits": "7"},
    )
    assert "isn't valid" in first.text
    assert "<Gather" in first.text

    second = _post(
        client,
        "/twilio/voice/gather?visit_id=V001",
        {"CallSid": "CA-invalid-1", "Digits": "9"},
    )
    assert "human colleague will call you back" in second.text
    assert "<Hangup" in second.text

    session = session_scope()
    try:
        assert session.get(Visit, "V001").status == "invalid_response"
        rows = session.scalars(select(CallResponse).where(CallResponse.visit_id == "V001").order_by(CallResponse.attempt_no)).all()
        assert [r.dtmf_key for r in rows] == ["7", "9"]
        assert all(r.response_status == "invalid_key" for r in rows)
    finally:
        session.close()

    logs = MongoStore().find(DECISION_LOGS, {"visit_id": "V001", "human_handoff": True})
    assert logs


def test_status_callback_no_answer_is_saved_once(client: TestClient):
    url = "/twilio/voice/status?visit_id=V002"
    data = {"CallSid": "CA-status-1", "CallStatus": "no-answer"}
    first = client.post(url, data=data)
    assert first.status_code == 204
    second = client.post(url, data=data)
    assert second.status_code == 204

    session = session_scope()
    try:
        assert session.get(Visit, "V002").status == "no_answer"
        rows = session.scalars(select(CallResponse).where(CallResponse.visit_id == "V002")).all()
        assert len(rows) == 1
        assert rows[0].channel == "no_answer"
        assert rows[0].human_handoff is True
    finally:
        session.close()

    logs = MongoStore().find(DECISION_LOGS, {"visit_id": "V002", "human_handoff": True})
    assert logs


def test_completed_call_after_invalid_key_hands_off(client: TestClient):
    _post(client, "/twilio/voice?visit_id=V005", {"CallSid": "CA-complete-1"})
    first = _post(
        client,
        "/twilio/voice/gather?visit_id=V005",
        {"CallSid": "CA-complete-1", "Digits": "7"},
    )
    assert "<Gather" in first.text
    status = client.post(
        "/twilio/voice/status?visit_id=V005",
        data={"CallSid": "CA-complete-1", "CallStatus": "completed"},
    )
    assert status.status_code == 204

    session = session_scope()
    try:
        assert session.get(Visit, "V005").status == "invalid_response"
        rows = session.scalars(
            select(CallResponse).where(CallResponse.visit_id == "V005").order_by(CallResponse.attempt_no)
        ).all()
        assert [r.dtmf_key for r in rows] == ["7"]
        assert rows[0].human_handoff is True
    finally:
        session.close()

    logs = MongoStore().find(DECISION_LOGS, {"visit_id": "V005", "human_handoff": True})
    assert logs


def test_cancel_webhook_flow(client: TestClient):
    _post(client, "/twilio/voice?visit_id=V006", {"CallSid": "CA-cancel-1"})
    response = _post(
        client,
        "/twilio/voice/gather?visit_id=V006",
        {"CallSid": "CA-cancel-1", "Digits": "2"},
    )
    assert "cancelled tomorrow's visit" in response.text
    assert "<Hangup" in response.text
    assert "<Gather" not in response.text

    session = session_scope()
    try:
        assert session.get(Visit, "V006").status == "cancelled"
        schedule_rows = session.scalars(select(FinalSchedule).where(FinalSchedule.visit_id == "V006")).all()
        assert schedule_rows == []
        rows = session.scalars(select(CallResponse).where(CallResponse.visit_id == "V006")).all()
        assert len(rows) == 1
        assert rows[0].dtmf_key == "2"
        assert rows[0].response_status == "key_accepted"
        assert rows[0].final_call_outcome == "cancelled"
        assert rows[0].human_handoff is False
    finally:
        session.close()

    docs = MongoStore().find(TRANSCRIPTS, {"visit_id": "V006", "test_case": "twilio"})
    assert docs
    assert docs[-1]["call_outcome"] == "cancelled"
    assert docs[-1]["final_status"] == "cancelled"


def test_reschedule_webhook_flow(client: TestClient):
    _post(client, "/twilio/voice?visit_id=V008", {"CallSid": "CA-reschedule-1"})
    menu = _post(
        client,
        "/twilio/voice/gather?visit_id=V008",
        {"CallSid": "CA-reschedule-1", "Digits": "3"},
    )
    assert "find a new time" in menu.text
    assert "<Gather" in menu.text

    details = _post(
        client,
        "/twilio/voice/gather?visit_id=V008",
        {
            "CallSid": "CA-reschedule-1",
            "SpeechResult": "The AC is not cooling. Landmark is near the community gate. Preferably around 5 pm.",
        },
    )
    assert "Your visit is rescheduled" in details.text
    assert "<Hangup" in details.text
    assert "<Gather" not in details.text

    session = session_scope()
    try:
        assert session.get(Visit, "V008").status == "rescheduled"
        rows = session.scalars(select(FinalSchedule).where(FinalSchedule.visit_id == "V008")).all()
        assert len(rows) == 1
        assert rows[0].slot_id == "S4"
        assert rows[0].technician_id == "T03"
        assert rows[0].status == "scheduled"
        responses = session.scalars(
            select(CallResponse).where(CallResponse.visit_id == "V008").order_by(CallResponse.attempt_no)
        ).all()
        assert [r.channel for r in responses] == ["dtmf", "speech"]
        assert responses[0].dtmf_key == "3"
        assert responses[1].response_status == "free_text"
        assert all(r.final_call_outcome == "rescheduled" for r in responses)
        assert all(r.human_handoff is False for r in responses)
    finally:
        session.close()

    docs = MongoStore().find(TRANSCRIPTS, {"visit_id": "V008", "test_case": "twilio"})
    assert docs
    assert docs[-1]["call_outcome"] == "rescheduled"
    assert docs[-1]["final_status"] == "scheduled"
    assert docs[-1]["extracted_json"]["preferred_slot"] == "S4"


def test_outbound_call_endpoint_with_mocked_client(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACtest")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+10000000000")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test")

    calls: list[dict] = []
    clients: list[tuple[str, str]] = []

    class FakeCall:
        sid = "CA-mock-outbound-1"
        status = "queued"

    class FakeCalls:
        def create(self, **kwargs):
            calls.append(kwargs)
            return FakeCall()

    class FakeClient:
        def __init__(self, account_sid, auth_token):
            clients.append((account_sid, auth_token))
            self.calls = FakeCalls()

    monkeypatch.setattr("twilio.rest.Client", FakeClient)

    response = client.post("/twilio/calls/V004")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["call_sid"] == "CA-mock-outbound-1"
    assert body["status"] == "queued"
    assert body["visit_id"] == "V004"
    assert clients == [("ACtest", "test-token")]
    assert len(calls) == 1
    kwargs = calls[0]
    assert kwargs["to"] == "+919876500004"
    assert kwargs["from_"] == "+10000000000"
    assert kwargs["url"] == "https://example.test/twilio/voice?visit_id=V004"
    assert kwargs["status_callback"] == "https://example.test/twilio/voice/status?visit_id=V004"
    assert kwargs["method"] == "POST"
    assert kwargs["status_callback_method"] == "POST"
    assert kwargs["status_callback_event"] == ["initiated", "ringing", "answered", "completed"]


def test_outbound_call_requires_twilio_settings(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    for name in (
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_FROM_NUMBER",
        "PUBLIC_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    response = client.post("/twilio/calls/V004")
    assert response.status_code == 503
    assert "Missing Twilio settings" in response.json()["detail"]


def _gather_action(xml_text: str) -> str:
    match = re.search(r'<Gather[^>]*\saction="([^"]+)"', html.unescape(xml_text))
    assert match, xml_text
    parsed = urlparse(match.group(1))
    return f"{parsed.path}?{parsed.query}"


def test_gather_retry_is_not_processed_twice(client: TestClient):
    voice = _post(client, "/twilio/voice?visit_id=V009", {"CallSid": "CA-retry-1"})
    menu_url = _gather_action(voice.text)
    assert "turn=1" in menu_url

    menu = _post(client, menu_url, {"CallSid": "CA-retry-1", "Digits": "1"})
    assert "appliance problem" in menu.text
    detail_url = _gather_action(menu.text)
    assert "turn=2" in detail_url

    # Same request again, as Twilio does on a retry.
    menu_retry = _post(client, menu_url, {"CallSid": "CA-retry-1", "Digits": "1"})
    assert menu_retry.text == menu.text

    session = session_scope()
    try:
        row = session.get(TwilioCallSession, "CA-retry-1")
        assert row is not None
        state = json.loads(row.state_json)
        assert state["attempt_no"] == 1
        assert state["turn"] == 1
        assert [t["channel"] for t in state["transcript"] if t["speaker"] == "customer"] == ["dtmf"]
    finally:
        session.close()

    details = "फ्रिज ठंडा नहीं कर रहा है। घर के पास वाली दुकान के सामने है। सुबह का समय ठीक है।"
    done = _post(client, detail_url, {"CallSid": "CA-retry-1", "SpeechResult": details})
    assert "Your visit is confirmed" in done.text
    assert "<Hangup" in done.text

    # Retry of the final turn returns the same reply and saves nothing twice.
    done_retry = _post(client, detail_url, {"CallSid": "CA-retry-1", "SpeechResult": details})
    assert done_retry.text == done.text

    session = session_scope()
    try:
        assert session.get(Visit, "V009").status == "confirmed"
        rows = session.scalars(select(FinalSchedule).where(FinalSchedule.visit_id == "V009")).all()
        assert len(rows) == 1
        row = session.get(TwilioCallSession, "CA-retry-1")
        assert row is not None and row.finalized is True
        assert json.loads(row.state_json)["turn"] == 2
    finally:
        session.close()

    docs = MongoStore().find(TRANSCRIPTS, {"visit_id": "V009", "test_case": "twilio"})
    assert len(docs) == 1


def test_call_session_survives_client_restart(client: TestClient):
    _post(client, "/twilio/voice?visit_id=V007", {"CallSid": "CA-restart-1"})
    first = _post(
        client,
        "/twilio/voice/gather?visit_id=V007",
        {"CallSid": "CA-restart-1", "Digits": "1"},
    )
    assert "appliance problem" in first.text

    session = session_scope()
    try:
        row = session.get(TwilioCallSession, "CA-restart-1")
        assert row is not None
        assert row.visit_id == "V007"
        assert row.phase == "detail"
        assert row.finalized is False
        assert "V007" in row.state_json
    finally:
        session.close()

    with TestClient(app) as restarted:
        resumed = _post(restarted, "/twilio/voice?visit_id=V007", {"CallSid": "CA-restart-1"})
        assert "appliance problem" in resumed.text
        second = _post(
            restarted,
            "/twilio/voice/gather?visit_id=V007",
            {
                "CallSid": "CA-restart-1",
                "SpeechResult": "The microwave oven isn't heating food. Landmark: near the community gate. Preferably around 3 pm.",
            },
        )
        assert "Your visit is confirmed" in second.text
        assert "<Hangup" in second.text

    session = session_scope()
    try:
        row = session.get(TwilioCallSession, "CA-restart-1")
        assert row.finalized is True
        assert row.phase == "done"
        assert session.get(Visit, "V007").status == "confirmed"
    finally:
        session.close()
