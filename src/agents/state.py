"""LangGraph state definition for one customer call."""
from __future__ import annotations

from typing import Any, TypedDict


class CustomerState(TypedDict, total=False):
    run_id: str
    test_case: str
    test_case_title: str

    customer_id: str
    visit_id: str
    customer_name: str
    phone: str
    appliance: str
    original_slot_id: str
    original_technician_id: str

    # simulated conversation
    script: list[dict[str, Any]]
    cursor: int
    attempt_no: int
    transcript: list[dict[str, Any]]
    customer_turns: list[dict[str, Any]]

    # interactive webhook mode (one customer turn per graph invoke)
    interactive: bool
    entry_node: str
    invalid_keys: list[str]
    greeted: bool
    # webhook retry protection (turn number sent in the gather action URL)
    turn: int
    last_response_xml: str | None

    # calling / detail state
    call_outcome: str
    reschedule_requested: bool
    asked_details: bool
    clarification_asked: bool
    awaiting_slot_choice: bool
    problem: str | None
    landmark: str | None
    preferred_slot: str | None
    preferred_slot_text: str | None
    preferred_slot_confidence: str
    assigned_slot_id: str | None
    assigned_technician_id: str | None
    language: str
    question: str | None
    extraction_engine: str | None

    # FAQ / RAG
    rag_log: list[dict[str, Any]]
    faq_handoff: bool

    # guardrails / handoff
    urgent: bool
    urgency_reason: str | None
    do_not_call: bool
    human_handoff: bool
    handoff_reason: str | None

    # structured JSON snapshot
    details: dict[str, Any]
    decision_logs: list[dict[str, Any]]
    reasoning_summary: str | None

    # outputs
    final_status: str | None
    final_schedule_status: str | None
    next_node: str
