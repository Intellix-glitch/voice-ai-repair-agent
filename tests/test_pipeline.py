"""End-to-end tests for the simulated day (8 required test cases + schedule/DB/Mongo checks)."""
from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.db_postgres import (
    CallResponse,
    Customer,
    FinalSchedule,
    Visit,
    WaitingListEntry,
    technician_slot_duplicates,
)
from src.run_day import run_day


@pytest.fixture(scope="module")
def result():
    return run_day(reset=True, write_outputs=False, verbose=False)


def _state(result, case):
    return next(s for s in result["call_states"] if s["test_case"] == case)


# --------------------------------------------------------------------------- #
# Required 8 test cases
# --------------------------------------------------------------------------- #
def test_case_1_wrong_key_saved_and_handoff(result):
    s = _state(result, "1")
    assert s["call_outcome"] == "invalid_response"
    assert s["human_handoff"] is True
    assert s["final_status"] == "needs_human"
    keys = [t["dtmf_key"] for t in s["customer_turns"]]
    assert keys == ["7", "9"]
    assert all(t["response_status"] == "invalid_key" for t in s["customer_turns"])
    # wrong key re-prompt appears before giving up
    agent_texts = [t["text"] for t in s["transcript"] if t["speaker"] == "agent"]
    assert any("isn't valid" in t for t in agent_texts)
    assert any("saved your response" in t for t in agent_texts)


def test_case_2_no_answer_saved(result):
    s = _state(result, "2")
    assert s["call_outcome"] == "no_answer"
    assert s["human_handoff"] is True
    assert s["customer_turns"][0]["channel"] == "no_answer"
    assert s["customer_turns"][0]["response_status"] == "no_answer"
    assert s["assigned_slot_id"] is None  # unconfirmed visit released


def test_case_3_confirm_then_withdraw_is_cancelled(result):
    s = _state(result, "3")
    assert s["call_outcome"] == "cancelled"
    assert s["human_handoff"] is False
    assert s["details"]["wants_cancel"] is True
    assert s["assigned_slot_id"] is None
    assert any("cancelled" in t["text"].lower() for t in s["transcript"] if t["speaker"] == "agent")


def test_case_4_vague_time_clarified_then_handoff(result):
    s = _state(result, "4")
    assert s["call_outcome"] == "needs_human"
    assert s["human_handoff"] is True
    assert "unclear" in s["handoff_reason"].lower()
    agent_texts = [t["text"] for t in s["transcript"] if t["speaker"] == "agent"]
    assert any("Do you mean 11:00-13:00" in t for t in agent_texts)  # clarification asked once
    assert s["clarification_asked"] is True
    assert s["assigned_slot_id"] is None


def test_case_5_full_slot_offered_alternative_and_rescheduled(result):
    s = _state(result, "5")
    assert s["call_outcome"] == "rescheduled"
    assert s["human_handoff"] is False
    assert s["assigned_slot_id"] == "S2"
    assert s["details"]["appliance_problem"] == "washing machine water leak"
    assert s["details"]["address_landmark"] == "opposite Sai Temple"
    agent_texts = [t["text"] for t in s["transcript"] if t["speaker"] == "agent"]
    assert any("09:00-11:00 is already full" in t for t in agent_texts)
    assert any("11:00-13:00" in t for t in agent_texts)


def test_case_6_burning_smell_is_urgent_handoff(result):
    s = _state(result, "6")
    assert s["urgent"] is True
    assert s["human_handoff"] is True
    assert s["final_status"] == "escalated_human"
    assert "burning smell" in s["handoff_reason"].lower()
    assert s["assigned_slot_id"] == "S1"
    assert any("stop using the appliance" in t["text"].lower() for t in s["transcript"] if t["speaker"] == "agent")


def test_case_7_cost_question_rag_miss_handoff(result):
    s = _state(result, "7")
    assert s["human_handoff"] is True
    assert s["call_outcome"] == "confirmed"
    assert s["final_status"] == "scheduled"  # confirmed visit stays on schedule
    assert s["rag_log"] and s["rag_log"][0]["grounded"] is True
    assert s["rag_log"][0]["needs_human"] is True
    assert "faq-exact-cost" in s["rag_log"][0]["source_ids"]
    assert "can't confirm an exact repair cost" in s["rag_log"][0]["answer"].lower()


def test_case_8_do_not_call(result):
    s = _state(result, "8")
    assert s["call_outcome"] == "do_not_call"
    assert s["do_not_call"] is True
    assert s["human_handoff"] is False
    assert s["assigned_slot_id"] is None
    agent_texts = [t["text"] for t in s["transcript"] if t["speaker"] == "agent"]
    assert any("do-not-call list" in t for t in agent_texts)


# --------------------------------------------------------------------------- #
# Hindi / English extraction
# --------------------------------------------------------------------------- #
def test_hindi_confirmation_extracts_json(result):
    s = _state(result, "normal-hi")
    assert s["call_outcome"] == "confirmed"
    assert s["language"] == "hi"
    details = s["details"]
    assert details["appliance_problem"] == "refrigerator not cooling"
    assert "घर के पास" in details["address_landmark"]
    assert details["preferred_slot"] == "S1"
    assert details["language"] == "hi"


def test_english_confirmation_extracts_json(result):
    s = _state(result, "normal-en")
    assert s["call_outcome"] == "confirmed"
    assert s["details"]["appliance_problem"] == "microwave oven not heating"
    assert s["details"]["address_landmark"] == "near the community gate"
    assert s["details"]["preferred_slot"] == "S4"


# --------------------------------------------------------------------------- #
# PostgreSQL (SQLAlchemy) checks
# --------------------------------------------------------------------------- #
def test_call_responses_saved_in_db(result):
    from src.db_postgres import session_scope

    session = session_scope()
    try:
        rows = session.scalars(select(CallResponse).order_by(CallResponse.response_id)).all()
    finally:
        session.close()
    assert len(rows) >= 10
    v1 = [r for r in rows if r.visit_id == "V001"]
    assert [r.dtmf_key for r in v1] == ["7", "9"]
    v2 = [r for r in rows if r.visit_id == "V002"]
    assert v2[0].channel == "no_answer" and v2[0].final_call_outcome == "no_answer"
    # every response persisted with the final outcome and handoff flag
    v4 = [r for r in rows if r.visit_id == "V004"]
    assert all(r.final_call_outcome == "needs_human" and r.human_handoff for r in v4)


def test_do_not_call_flag_persisted(result):
    from src.db_postgres import session_scope

    session = session_scope()
    try:
        c008 = session.get(Customer, "C008")
        assert c008.do_not_call is True
        assert session.get(Customer, "C009").do_not_call is False
        assert session.get(Visit, "V008").status == "do_not_call"
    finally:
        session.close()


def test_same_technician_slot_cannot_be_booked_twice(result):
    from src.db_postgres import session_scope

    session = session_scope()
    try:
        assert technician_slot_duplicates(session, __import__("src.config", fromlist=["tomorrow_date"]).tomorrow_date()) == []
        row = session.scalars(select(FinalSchedule).limit(1)).one()
        session.add(
            FinalSchedule(
                visit_id=None,
                customer_id="C011",
                technician_id=row.technician_id,
                visit_date=row.visit_date,
                slot_id=row.slot_id,
                status="scheduled",
                reason="duplicate attempt (must fail)",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()


def test_schedule_fills_waiting_list_from_freed_slots(result):
    from src.db_postgres import session_scope

    batch = result["batch"]
    assigned = [w for w in batch["waiting_list"] if w["assigned"]]
    assert len(assigned) == 4
    by_id = {w["waiting_id"]: w for w in assigned}
    assert by_id["W001"]["slot_id"] == "S1"  # preferred slot was freed by case 1
    assert by_id["W002"]["slot_id"] == "S2"  # preferred S1 full -> next available
    assert "full" in by_id["W002"]["reason"]
    assert by_id["W003"]["slot_id"] == "S3"
    assert by_id["W004"]["slot_id"] == "S2" and by_id["W004"]["technician_id"] == "T03"

    session = session_scope()
    try:
        entries = session.scalars(select(WaitingListEntry)).all()
        assert all(e.status == "scheduled" for e in entries)
        rows = session.scalars(select(FinalSchedule)).all()
        assert len(rows) == 9
        # slots released by cancellations/unconfirmed visits are reused, never double-booked
        visit_ids = [r.visit_id for r in rows if r.visit_id]
        assert sorted(visit_ids) == ["V005", "V006", "V007", "V009", "V010"]
    finally:
        session.close()


def test_human_queue_has_expected_cases(result):
    queue_ids = {h["customer_id"] for h in result["batch"]["human_queue"]}
    assert queue_ids == {"C001", "C002", "C004", "C006", "C007"}
    reasons = {h["customer_id"]: h["reason"] for h in result["batch"]["human_queue"]}
    assert "invalid IVR keys" in reasons["C001"]
    assert "No answer" in reasons["C002"]
    assert "unclear" in reasons["C004"].lower()
    assert "Urgent" in reasons["C006"]
    assert "repair cost" in reasons["C007"].lower()
    # every human queue entry has a one-line reason
    assert all(h["reason"] and "\n" not in h["reason"] for h in result["batch"]["human_queue"])


def test_schedule_query_by_technician(result):
    rows = result["batch"]["schedule_rows"]
    assert len(rows) == 9
    by_visit = {r["visit_id"]: r for r in rows if r["visit_id"]}
    assert by_visit["V006"]["status"] == "escalated_human"
    assert by_visit["V005"]["slot_window"] == "11:00-13:00"
    assert by_visit["V006"]["technician_name"] == "Imran Shaikh"
    # cancelled / DNC / unconfirmed visits are not on the schedule
    for missing in ("V001", "V002", "V003", "V004", "V008"):
        assert missing not in by_visit
    assert all(r["reason"] and "\n" not in r["reason"] for r in rows)


# --------------------------------------------------------------------------- #
# MongoDB checks (JSON fallback backend in tests, same query as real Mongo)
# --------------------------------------------------------------------------- #
def test_mongo_saved_document_and_human_query(result):
    doc = result["saved_mongo_document"]
    assert doc is not None
    assert doc["run_id"] == result["run_id"]
    assert doc["transcript"]
    assert "extracted_json" in doc
    assert doc["human_handoff"] is True
    assert doc["phone_masked"].startswith("******")
    assert "98765" not in doc["phone_masked"]

    human_cases = result["human_cases"]
    assert {h["customer_id"] for h in human_cases} == {"C001", "C002", "C004", "C006", "C007"}
    assert all(h["decision_type"] == "human_handoff" for h in human_cases)
