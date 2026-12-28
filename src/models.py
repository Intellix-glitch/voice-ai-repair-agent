"""Pydantic schemas used for LangChain structured output and stored JSON."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["en", "hi", "hinglish", "unknown"]
SlotId = Literal["S1", "S2", "S3", "S4"]


class ExtractedDetails(BaseModel):
    """The JSON shape the Detail agent must produce from a free-text / speech reply."""

    customer_id: str
    visit_id: str | None = None
    language: Language = "unknown"
    appliance_problem: str | None = None
    address_landmark: str | None = None
    preferred_slot_text: str | None = None
    preferred_slot: SlotId | None = None
    preferred_slot_confidence: Literal["high", "low", "none"] = "none"
    urgency: Literal["normal", "urgent"] = "normal"
    urgency_reason: str | None = None
    wants_human: bool = False
    do_not_call: bool = False
    wants_cancel: bool = False
    question: str | None = None
    notes: str | None = None


class RAGAnswer(BaseModel):
    """Structured output for the RAG node."""

    answer: str
    grounded: bool = Field(description="True only if the answer is supported by the retrieved FAQ/price list text")
    needs_human: bool = Field(description="True if the FAQ says a human must handle this, or the answer is missing")
    source_ids: list[str] = Field(default_factory=list)


class ScheduleDecision(BaseModel):
    """One-line decision record produced by the Decision agent."""

    decision_type: str
    customer_id: str | None = None
    visit_id: str | None = None
    technician_id: str | None = None
    slot_id: str | None = None
    decision: str
    reason: str
    human_handoff: bool = False
    handoff_reason: str | None = None
