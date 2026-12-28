"""LangGraph nodes and graph for one customer call.

Flow:
START -> calling_agent --(confirmed/reschedule)--> detail_agent <--> faq_agent (RAG)
  |                                                   |
  +--(cancel/no-answer/invalid/DNC)-----------------> decision_agent
detail_agent --(complete / unclear / urgent)---------> decision_agent
decision_agent --(handoff needed)--> human_handoff -> END

decision_agent also persists the final schedule row, visit status and every
saved call response to PostgreSQL before routing to human_handoff or END.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src import llm
from src.agents.state import CustomerState
from src.db_postgres import CallResponse, Customer, FinalSchedule, Technician, Visit, mark_do_not_call
from src.domain import MAX_INVALID_KEY_ATTEMPTS, SLOT_BY_ID, TECHNICIAN_IDS
from src.knowledge_base import KnowledgeBase
from src.schedule_board import ScheduleBoard


@dataclass
class AgentServices:
    session_factory: Callable[[], Session]
    board: ScheduleBoard
    rag: KnowledgeBase
    visit_date: date
    run_id: str


def _append(state: CustomerState, key: str, item: Any) -> None:
    items = list(state.get(key) or [])
    items.append(item)
    state[key] = items  # type: ignore[literal-required]


def _say(state: CustomerState, text: str, channel: str = "voice") -> None:
    _append(state, "transcript", {"speaker": "agent", "text": text, "channel": channel})


class CustomerGraphNodes:
    def __init__(self, services: AgentServices):
        self.services = services

    # ------------------------------------------------------------------ #
    # 1. Calling agent (IVR menu)
    # ------------------------------------------------------------------ #
    def calling_agent(self, state: CustomerState) -> CustomerState:
        board = self.services.board
        visit_id = state["visit_id"]
        customer_id = state["customer_id"]
        name = state["customer_name"]
        appliance = state.get("appliance", "appliance")
        script = list(state.get("script") or [])
        cursor = int(state.get("cursor", 0))
        attempt = int(state.get("attempt_no", 0))

        if not state.get("greeted"):
            _say(
                state,
                f"Hello {name}, this is Home Services calling about tomorrow's repair visit for your {appliance}. "
                "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
            )
            state["greeted"] = True
        state["call_outcome"] = "in_progress"
        invalid_keys: list[str] = list(state.get("invalid_keys") or [])

        while cursor < len(script):
            entry = script[cursor]
            cursor += 1
            state["cursor"] = cursor

            if entry["type"] == "no_answer":
                attempt += 1
                state["attempt_no"] = attempt
                text = "No answer after 3 rings (simulated timeout)."
                _append(state, "transcript", {"speaker": "system", "text": text, "channel": "no_answer"})
                _append(
                    state,
                    "customer_turns",
                    {
                        "attempt_no": attempt,
                        "channel": "no_answer",
                        "dtmf_key": None,
                        "message_text": text,
                        "response_status": "no_answer",
                    },
                )
                board.release(visit_id)
                state["call_outcome"] = "no_answer"
                state["human_handoff"] = True
                state["handoff_reason"] = f"No answer after 3 rings for {name} — visit unconfirmed; callback queued for human"
                state["reasoning_summary"] = "No answer — call outcome saved; slot released and human callback queued"
                _say(state, "No answer received. I've saved this as 'no answer' and a human colleague will try a callback later.")
                state["next_node"] = "decision"
                return state

            if entry["type"] != "dtmf":
                # A free-text/voice reply before any key press: treat it as a reply to the menu.
                text = entry.get("text", "")
                attempt += 1
                state["attempt_no"] = attempt
                _append(state, "transcript", {"speaker": "customer", "text": text, "channel": entry.get("channel", "speech")})
                _append(
                    state,
                    "customer_turns",
                    {
                        "attempt_no": attempt,
                        "channel": "speech",
                        "dtmf_key": None,
                        "message_text": text,
                        "response_status": "free_text",
                    },
                )
                state["call_outcome"] = "needs_human"
                state["human_handoff"] = True
                state["handoff_reason"] = f"Customer replied with free text at the IVR menu: '{text}'"
                state["next_node"] = "decision"
                return state

            key = str(entry.get("key"))
            attempt += 1
            state["attempt_no"] = attempt
            _append(state, "transcript", {"speaker": "customer", "text": f"[key {key}]", "channel": "dtmf"})

            if key == "1":
                _append(
                    state,
                    "customer_turns",
                    {"attempt_no": attempt, "channel": "dtmf", "dtmf_key": key, "message_text": None, "response_status": "key_accepted"},
                )
                state["call_outcome"] = "confirmed"
                assignment = board.get_for_visit(visit_id)
                if assignment:
                    state["assigned_slot_id"] = assignment.slot_id
                    state["assigned_technician_id"] = assignment.technician_id
                _say(state, f"Thank you, {name}! Tomorrow's visit is confirmed. I just need a few details.")
                if state.get("interactive"):
                    _say(state, "Please tell me the appliance problem, a nearby landmark, and your preferred time slot.")
                    state["asked_details"] = True
                    state["next_node"] = "wait"
                else:
                    state["next_node"] = "detail"
                return state

            if key == "2":
                _append(
                    state,
                    "customer_turns",
                    {"attempt_no": attempt, "channel": "dtmf", "dtmf_key": key, "message_text": None, "response_status": "key_accepted"},
                )
                board.release(visit_id)
                state["call_outcome"] = "cancelled"
                state["reasoning_summary"] = "Customer pressed 2 to cancel — visit cancelled and slot released"
                _say(state, "No problem. I've cancelled tomorrow's visit. Thank you for letting us know.")
                state["next_node"] = "decision"
                return state

            if key == "3":
                _append(
                    state,
                    "customer_turns",
                    {"attempt_no": attempt, "channel": "dtmf", "dtmf_key": key, "message_text": None, "response_status": "key_accepted"},
                )
                board.release(visit_id)
                state["reschedule_requested"] = True
                state["call_outcome"] = "reschedule_pending"
                state["assigned_slot_id"] = None
                state["assigned_technician_id"] = None
                _say(state, "Sure, let's find a new time for you.")
                if state.get("interactive"):
                    _say(state, "Please tell me the appliance problem, a nearby landmark, and your preferred time slot.")
                    state["asked_details"] = True
                    state["next_node"] = "wait"
                else:
                    state["next_node"] = "detail"
                return state

            # Wrong key
            invalid_keys.append(key)
            state["invalid_keys"] = invalid_keys
            _append(
                state,
                "customer_turns",
                {"attempt_no": attempt, "channel": "dtmf", "dtmf_key": key, "message_text": None, "response_status": "invalid_key"},
            )
            if len(invalid_keys) >= MAX_INVALID_KEY_ATTEMPTS:
                board.release(visit_id)
                state["call_outcome"] = "invalid_response"
                state["human_handoff"] = True
                state["handoff_reason"] = (
                    f"Pressed invalid IVR keys {', '.join(invalid_keys)} — no valid choice saved; manual callback queued"
                )
                state["reasoning_summary"] = "Invalid keys twice — saved every press; visit unconfirmed and handed to human callback"
                _say(
                    state,
                    "Sorry, that option isn't valid. We didn't receive a valid choice, so I've saved your response "
                    "and a human colleague will call you back.",
                )
                state["next_node"] = "decision"
                return state

            _say(state, "Sorry, that option isn't valid. Please press 1 to confirm, 2 to cancel, or 3 to reschedule.")
            if state.get("interactive"):
                state["next_node"] = "wait"
                return state

        # Script exhausted without any choice (defensive)
        board.release(visit_id)
        state["call_outcome"] = "invalid_response"
        state["human_handoff"] = True
        state["handoff_reason"] = "No valid menu choice received — manual callback queued"
        state["next_node"] = "decision"
        return state

    # ------------------------------------------------------------------ #
    # 2. Detail agent (NLU -> structured JSON, slot selection, guardrails)
    # ------------------------------------------------------------------ #
    def detail_agent(self, state: CustomerState) -> CustomerState:
        board = self.services.board
        visit_id = state["visit_id"]
        customer_id = state["customer_id"]
        script = list(state.get("script") or [])
        cursor = int(state.get("cursor", 0))

        if not state.get("asked_details"):
            _say(state, "Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?")
            state["asked_details"] = True

        if cursor >= len(script):
            return self._finalize_or_handoff_incomplete(state)

        entry = script[cursor]
        cursor += 1
        state["cursor"] = cursor
        if entry["type"] != "text":
            # Unexpected scripted key press during detail: ignore safely.
            if state.get("interactive"):
                state["next_node"] = "wait"
            else:
                state["next_node"] = "detail" if cursor < len(script) else "decision"
            return state

        msg = entry.get("text", "")
        channel = "speech" if entry.get("channel") == "speech" else "text"
        attempt = int(state.get("attempt_no", 0)) + 1
        state["attempt_no"] = attempt
        _append(state, "transcript", {"speaker": "customer", "text": msg, "channel": channel})
        _append(
            state,
            "customer_turns",
            {"attempt_no": attempt, "channel": channel, "dtmf_key": None, "message_text": msg, "response_status": "free_text"},
        )

        extracted, engine = llm.extract_details(msg, customer_id, visit_id)
        state["extraction_engine"] = engine

        details = dict(state.get("details") or {})
        details.update(extracted.model_dump())
        state["details"] = details
        if extracted.language != "unknown":
            state["language"] = extracted.language

        # --- Guardrail: do-not-call ---------------------------------------
        if extracted.do_not_call:
            board.release(visit_id)
            state["assigned_slot_id"] = None
            state["assigned_technician_id"] = None
            session = self.services.session_factory()
            try:
                mark_do_not_call(session, customer_id)
            finally:
                session.close()
            state["do_not_call"] = True
            state["call_outcome"] = "do_not_call"
            state["reasoning_summary"] = "Do-not-call request — visit cancelled, number added to do-not-call list, no handoff needed"
            _say(
                state,
                "Understood. I've recorded your request and added this number to our do-not-call list. "
                "Tomorrow's visit is cancelled and you will not receive further calls.",
            )
            state["next_node"] = "decision"
            return state

        # --- Guardrail: urgent safety issue --------------------------------
        if extracted.urgency == "urgent":
            self._merge_common(state, extracted)
            state["urgent"] = True
            state["urgency_reason"] = extracted.urgency_reason
            state["human_handoff"] = True
            state["handoff_reason"] = (
                f"Urgent safety risk reported ({extracted.urgency_reason}) — immediate human escalation required"
            )
            if state.get("call_outcome") == "reschedule_pending" and not board.get_for_visit(visit_id):
                state["call_outcome"] = "needs_human"
            _say(
                state,
                "Please stop using the appliance and switch off its power supply right away. "
                "I'm marking this as urgent, and a human colleague will call you back immediately to guide you.",
            )
            state["next_node"] = "decision"
            return state

        # --- Contradiction / cancellation ("Actually, I will not be home") ---
        if extracted.wants_cancel:
            board.release(visit_id)
            state["assigned_slot_id"] = None
            state["assigned_technician_id"] = None
            state["call_outcome"] = "cancelled"
            state["details"] = {**dict(state.get("details") or {}), "wants_cancel": True}
            state["reasoning_summary"] = (
                "Customer withdrew consent / cancelled after confirming ('will not be home') — visit cancelled and slot released"
            )
            _say(
                state,
                "Understood — I've updated your booking: tomorrow's visit is cancelled. You can book again anytime.",
            )
            state["next_node"] = "decision"
            return state

        # Merge free-text fields from this turn (problem / landmark) early so that
        # messages combining details with a slot choice are not lost.
        self._merge_common(state, extracted)

        # --- Time slot handling --------------------------------------------
        requested_slot = extracted.preferred_slot
        confidence = extracted.preferred_slot_confidence
        if extracted.preferred_slot_text:
            state["preferred_slot_text"] = extracted.preferred_slot_text

        if requested_slot and confidence == "high":
            requested_label = SLOT_BY_ID[requested_slot]["label"]
            own = board.get_for_visit(visit_id)
            own_customer = board.get_for_customer(customer_id)
            already_there = (own and own.slot_id == requested_slot) or (
                own_customer and own_customer.customer_id == customer_id and own_customer.slot_id == requested_slot
            )
            if board.is_full(requested_slot) and not already_there:
                alternatives = board.free_slot_labels() or "none left today"
                state["awaiting_slot_choice"] = True
                state["preferred_slot"] = None
                self._merge_common(state, extracted)
                _say(
                    state,
                    f"Sorry, {requested_label} is already full. Available slots tomorrow: {alternatives}. "
                    "Which one would you prefer?",
                )
                state["next_node"] = "wait" if state.get("interactive") else "detail"
                return state

            if already_there:
                assignment = own or own_customer
                # already_there only when assignment is truthy
                assert assignment is not None
            else:
                if own:
                    board.release(visit_id)
                assignment = board.assign(customer_id, requested_slot, visit_id=visit_id)
                if assignment is None:
                    alternatives = board.free_slot_labels() or "none left today"
                    state["awaiting_slot_choice"] = True
                    state["preferred_slot"] = None
                    self._merge_common(state, extracted)
                    _say(
                        state,
                        f"Sorry, {requested_label} just filled up. Available slots tomorrow: {alternatives}. "
                        "Which one would you prefer?",
                    )
                    state["next_node"] = "wait" if state.get("interactive") else "detail"
                    return state
            state["preferred_slot"] = requested_slot
            state["preferred_slot_confidence"] = "high"
            state["assigned_slot_id"] = assignment.slot_id
            state["assigned_technician_id"] = assignment.technician_id
            state["awaiting_slot_choice"] = False
            state["details"] = {
                **dict(state.get("details") or {}),
                "preferred_slot": requested_slot,
                "preferred_slot_confidence": "high",
                "preferred_slot_text": state.get("preferred_slot_text"),
            }

        elif confidence == "low":
            self._merge_common(state, extracted)
            if not state.get("clarification_asked"):
                state["clarification_asked"] = True
                state["details"] = {
                    **dict(state.get("details") or {}),
                    "preferred_slot": None,
                    "preferred_slot_confidence": "low",
                }
                _say(
                    state,
                    "I want to make sure we book the right window. Do you mean 11:00-13:00, 14:00-16:00 (after lunch), "
                    "or 16:00-18:00?",
                )
                state["next_node"] = "wait" if state.get("interactive") else "detail"
                return state

            # Still vague after one clarification -> human handoff
            board.release(visit_id)
            state["call_outcome"] = "needs_human"
            state["human_handoff"] = True
            first_text = state.get("preferred_slot_text")
            state["handoff_reason"] = (
                f"Preferred time slot unclear after clarification — customer said \"{msg}\""
                + (f" (earlier: \"{first_text}\")" if first_text and first_text not in msg else "")
            )
            _say(
                state,
                "I'm not sure which time window you mean, so I'm passing this to a human colleague who will call you "
                "to confirm the time.",
            )
            state["next_node"] = "decision"
            return state

        # --- FAQ / RAG question --------------------------------------------
        if extracted.question:
            state["question"] = extracted.question
            state["details"] = {**dict(state.get("details") or {}), "question": extracted.question}
            state["next_node"] = "faq"
            return state

        # --- Completeness check --------------------------------------------
        if self._details_complete(state):
            return self._finalize_confirmed(state)

        if state.get("interactive"):
            if int(state.get("attempt_no", 0)) >= 4:
                return self._finalize_or_handoff_incomplete(state)
            missing = self._missing_fields(state)
            _say(state, "Thanks. Could you also share " + self._natural_list(missing) + "?")
            state["next_node"] = "wait"
            return state

        if cursor < len(script):
            missing = self._missing_fields(state)
            _say(state, "Thanks. Could you also share " + self._natural_list(missing) + "?")
            state["next_node"] = "detail"
            return state

        return self._finalize_or_handoff_incomplete(state)

    # ------------------------------------------------------------------ #
    # 3. RAG node
    # ------------------------------------------------------------------ #
    def faq_agent(self, state: CustomerState) -> CustomerState:
        question = state.get("question")
        if not question:
            state["next_node"] = "wait" if state.get("interactive") else "detail"
            return state

        result = self.services.rag.answer(question, use_llm=True)
        _append(
            state,
            "rag_log",
            {
                "question": question,
                "answer": result["answer"],
                "grounded": result["grounded"],
                "needs_human": result["needs_human"],
                "source_ids": result.get("source_ids", []),
                "top_score": round(float(result.get("top_score", 0.0)), 3),
            },
        )
        state["question"] = None
        _say(state, result["answer"])

        if not result["grounded"]:
            state["faq_handoff"] = True
            state["human_handoff"] = True
            state["handoff_reason"] = (
                f"FAQ miss: \"{question}\" is not covered in the FAQ/price list — passed to human"
            )
            state["next_node"] = "decision"
            return state

        if result["needs_human"]:
            state["faq_handoff"] = True
            state["human_handoff"] = True
            state["handoff_reason"] = (
                f"Customer asked \"{question}\" — exact answer requires a human ({', '.join(result.get('source_ids', []))})"
            )
            if "human" not in result["answer"].lower():
                _say(state, "I'm passing this to a human colleague who can help you with that.")
            state["next_node"] = "decision"
            return state

        state["faq_handoff"] = False
        state["next_node"] = "wait" if state.get("interactive") else "detail"
        return state

    # ------------------------------------------------------------------ #
    # 4. Decision agent (per-customer scheduling + persistence)
    # ------------------------------------------------------------------ #
    def decision_agent(self, state: CustomerState) -> CustomerState:
        services = self.services
        board = services.board
        visit_id = state["visit_id"]
        customer_id = state["customer_id"]
        outcome = state.get("call_outcome", "needs_human")
        handoff = bool(state.get("human_handoff"))
        handoff_reason = state.get("handoff_reason")
        final_schedule_status: str | None = None
        decision_type = "call_outcome"
        decision = outcome
        reason = state.get("reasoning_summary") or handoff_reason or ""

        session = services.session_factory()
        try:
            visit = session.get(Visit, visit_id)
            assignment = board.get_for_visit(visit_id)

            if outcome in ("confirmed", "rescheduled") and assignment is not None:
                technician = session.get(Technician, assignment.technician_id)
                tech_name = technician.name if technician else assignment.technician_id
                label = SLOT_BY_ID[assignment.slot_id]["label"]
                if state.get("urgent"):
                    final_schedule_status = "escalated_human"
                    reason = (
                        f"Confirmed with urgent safety complaint ({state.get('urgency_reason')}) — "
                        f"slot {label} kept with {tech_name} and escalated to a human"
                    )
                    decision = "scheduled_escalated_to_human"
                else:
                    final_schedule_status = "scheduled"
                    base = (
                        f"Rescheduled on call to {label} with {tech_name}"
                        if outcome == "rescheduled"
                        else f"Confirmed on call — visit kept at {label} with {tech_name}"
                    )
                    reason = base + (f"; also handed to human: {handoff_reason}" if handoff else "")
                    decision = "scheduled"
                decision_type = "schedule_assignment"
                try:
                    session.add(
                        FinalSchedule(
                            visit_id=visit_id,
                            customer_id=customer_id,
                            technician_id=assignment.technician_id,
                            visit_date=services.visit_date,
                            slot_id=assignment.slot_id,
                            status=final_schedule_status,
                            reason=reason,
                        )
                    )
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    # Unique constraint (technician_id, visit_date, slot_id) hit -> never double-book.
                    board.release(visit_id)
                    outcome = "needs_human"
                    handoff = True
                    final_schedule_status = None
                    handoff_reason = (
                        f"Slot conflict: {label} with {tech_name} was already booked — handed to human to rebook"
                    )
                    state["human_handoff"] = True
                    state["handoff_reason"] = handoff_reason
                    decision_type = "call_outcome"
                    decision = "slot_conflict"
                    reason = handoff_reason
                    visit = session.get(Visit, visit_id)
                if visit is not None:
                    visit.status = outcome
            else:
                # Not scheduled: cancelled, DNC, no answer, invalid keys, unclear or urgent reschedule.
                if outcome == "cancelled":
                    reason = state.get("reasoning_summary") or "Cancelled on call — slot released to waiting list"
                elif outcome == "do_not_call":
                    reason = state.get("reasoning_summary") or "Do-not-call request — visit cancelled and slot released"
                elif outcome == "no_answer":
                    reason = handoff_reason or "No answer — visit unconfirmed; callback queued for human"
                elif outcome == "invalid_response":
                    reason = handoff_reason or "Invalid key presses — visit unconfirmed; callback queued for human"
                elif outcome == "needs_human":
                    reason = handoff_reason or "Unclear request — visit not scheduled; handed to human"
                decision = outcome
                if outcome in ("confirmed", "rescheduled"):
                    # confirmed but no assignment (defensive)
                    outcome = "needs_human"
                    handoff = True
                if visit is not None:
                    visit.status = outcome
            session.commit()

            # Save every customer response (wrong keys, no answer, free text)
            for turn in state.get("customer_turns") or []:
                session.add(
                    CallResponse(
                        visit_id=visit_id,
                        customer_id=customer_id,
                        attempt_no=turn["attempt_no"],
                        channel=turn["channel"],
                        dtmf_key=turn.get("dtmf_key"),
                        message_text=turn.get("message_text"),
                        response_status=turn["response_status"],
                        final_call_outcome=outcome,
                        human_handoff=handoff,
                        handoff_reason=handoff_reason,
                    )
                )
            session.commit()
        finally:
            session.close()

        state["call_outcome"] = outcome
        state["human_handoff"] = handoff
        state["handoff_reason"] = handoff_reason
        if final_schedule_status:
            state["final_status"] = final_schedule_status
            state["final_schedule_status"] = final_schedule_status
        else:
            state["final_status"] = outcome if not handoff else ("needs_human" if outcome not in ("confirmed", "rescheduled") else outcome)
        state["reasoning_summary"] = reason

        _append(
            state,
            "decision_logs",
            {
                "decision_type": decision_type,
                "customer_id": customer_id,
                "visit_id": visit_id,
                "technician_id": state.get("assigned_technician_id") if final_schedule_status else None,
                "slot_id": state.get("assigned_slot_id") if final_schedule_status else None,
                "decision": decision,
                "reason": reason,
                "human_handoff": False,
                "handoff_reason": None,
            },
        )
        state["next_node"] = "human_handoff" if handoff else "end"
        return state

    # ------------------------------------------------------------------ #
    # 5. Human handoff node
    # ------------------------------------------------------------------ #
    def human_handoff(self, state: CustomerState) -> CustomerState:
        reason = state.get("handoff_reason") or "Unresolved customer request"
        _append(
            state,
            "decision_logs",
            {
                "decision_type": "human_handoff",
                "customer_id": state.get("customer_id"),
                "visit_id": state.get("visit_id"),
                "technician_id": state.get("assigned_technician_id") if state.get("final_schedule_status") else None,
                "slot_id": state.get("assigned_slot_id") if state.get("final_schedule_status") else None,
                "decision": "sent_to_human_queue",
                "reason": reason,
                "final_schedule_status": state.get("final_schedule_status"),
                "human_handoff": True,
                "handoff_reason": reason,
            },
        )
        state["next_node"] = "end"
        return state

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _merge_common(self, state: CustomerState, extracted) -> None:
        if extracted.appliance_problem:
            state["problem"] = extracted.appliance_problem
        if extracted.address_landmark:
            state["landmark"] = extracted.address_landmark
        if extracted.appliance_problem or extracted.address_landmark:
            details = dict(state.get("details") or {})
            if extracted.appliance_problem:
                details["appliance_problem"] = extracted.appliance_problem
            if extracted.address_landmark:
                details["address_landmark"] = extracted.address_landmark
            state["details"] = details

    @staticmethod
    def _details_complete(state: CustomerState) -> bool:
        return bool(state.get("problem") and state.get("landmark") and state.get("assigned_slot_id"))

    @staticmethod
    def _missing_fields(state: CustomerState) -> list[str]:
        missing = []
        if not state.get("problem"):
            missing.append("appliance problem")
        if not state.get("landmark"):
            missing.append("address landmark")
        if not state.get("assigned_slot_id"):
            missing.append("preferred time slot")
        return missing

    @staticmethod
    def _natural_list(items: list[str]) -> str:
        if len(items) <= 1:
            return "".join(items)
        return ", ".join(items[:-1]) + " and " + items[-1]

    def _finalize_confirmed(self, state: CustomerState) -> CustomerState:
        board = self.services.board
        slot_id = state["assigned_slot_id"]
        assert slot_id
        label = SLOT_BY_ID[slot_id]["label"]
        outcome = "rescheduled" if (state.get("reschedule_requested") or slot_id != state.get("original_slot_id")) else "confirmed"
        state["call_outcome"] = outcome
        state["preferred_slot"] = slot_id
        state["preferred_slot_confidence"] = "high"
        state["details"] = {
            **dict(state.get("details") or {}),
            "customer_id": state["customer_id"],
            "visit_id": state["visit_id"],
            "language": state.get("language", "unknown"),
            "appliance_problem": state.get("problem"),
            "address_landmark": state.get("landmark"),
            "preferred_slot_text": state.get("preferred_slot_text"),
            "preferred_slot": slot_id,
            "preferred_slot_confidence": "high",
            "urgency": "urgent" if state.get("urgent") else "normal",
            "urgency_reason": state.get("urgency_reason"),
            "wants_human": bool(state.get("human_handoff")),
            "do_not_call": bool(state.get("do_not_call")),
            "wants_cancel": False,
            "question": None,
        }
        state["reasoning_summary"] = (
            f"{outcome.capitalize()} — problem: {state.get('problem')}; landmark: {state.get('landmark')}; "
            f"slot {label} with {state.get('assigned_technician_id')}"
        )
        verb = "rescheduled" if outcome == "rescheduled" else "confirmed"
        _say(
            state,
            f"Thank you. I've noted the problem: {state.get('problem')}. Landmark: {state.get('landmark')}. "
            f"Your visit is {verb} for tomorrow, {label}. You will get an SMS with the technician's details.",
        )
        state["next_node"] = "decision"
        return state

    def _finalize_or_handoff_incomplete(self, state: CustomerState) -> CustomerState:
        if self._details_complete(state):
            return self._finalize_confirmed(state)

        missing = self._missing_fields(state)
        board = self.services.board
        reason = f"Incomplete details after call — missing {', '.join(missing)}"
        state["human_handoff"] = True
        state["handoff_reason"] = reason
        if state.get("call_outcome") == "reschedule_pending":
            board.release(state["visit_id"])
            state["call_outcome"] = "needs_human"
        state["reasoning_summary"] = reason
        _say(
            state,
            f"I'm missing a few details ({', '.join(missing)}), so I'm passing this to a human colleague "
            "who will call you to complete the booking.",
        )
        state["next_node"] = "decision"
        return state


def build_customer_graph(services: AgentServices) -> CompiledStateGraph:
    nodes = CustomerGraphNodes(services)
    graph = StateGraph(CustomerState)
    graph.add_node("calling_agent", nodes.calling_agent)
    graph.add_node("detail_agent", nodes.detail_agent)
    graph.add_node("faq_agent", nodes.faq_agent)
    graph.add_node("decision_agent", nodes.decision_agent)
    graph.add_node("human_handoff", nodes.human_handoff)

    graph.add_conditional_edges(
        START,
        lambda s: s.get("entry_node") or "calling_agent",
        {"calling_agent": "calling_agent", "detail_agent": "detail_agent", "decision_agent": "decision_agent"},
    )
    graph.add_conditional_edges(
        "calling_agent",
        lambda s: s.get("next_node", "decision"),
        {"detail": "detail_agent", "decision": "decision_agent", "wait": END},
    )
    graph.add_conditional_edges(
        "detail_agent",
        lambda s: s.get("next_node", "detail"),
        {"detail": "detail_agent", "faq": "faq_agent", "decision": "decision_agent", "wait": END},
    )
    graph.add_conditional_edges(
        "faq_agent",
        lambda s: s.get("next_node", "detail"),
        {"detail": "detail_agent", "decision": "decision_agent", "wait": END},
    )
    graph.add_conditional_edges(
        "decision_agent",
        lambda s: "human_handoff" if s.get("human_handoff") else END,
        {"human_handoff": "human_handoff", END: END},
    )
    graph.add_edge("human_handoff", END)
    return graph.compile()


def initial_state_for_call(call: dict[str, Any], services: AgentServices, session: Session) -> CustomerState:
    visit_id = call["visit_id"]
    visit = session.get(Visit, visit_id)
    customer = session.get(Customer, visit.customer_id) if visit else None
    assert visit and customer, f"Missing mock visit/customer for {visit_id}"
    return {
        "run_id": services.run_id,
        "test_case": call.get("test_case", ""),
        "test_case_title": call.get("title", ""),
        "customer_id": customer.customer_id,
        "visit_id": visit.visit_id,
        "customer_name": customer.name,
        "phone": customer.phone,
        "appliance": visit.appliance,
        "original_slot_id": visit.slot_id,
        "original_technician_id": visit.technician_id,
        "script": list(call["script"]),
        "cursor": 0,
        "attempt_no": 0,
        "transcript": [],
        "customer_turns": [],
        "call_outcome": "in_progress",
        "reschedule_requested": False,
        "asked_details": False,
        "clarification_asked": False,
        "awaiting_slot_choice": False,
        "problem": None,
        "landmark": None,
        "preferred_slot": None,
        "preferred_slot_text": None,
        "preferred_slot_confidence": "none",
        "assigned_slot_id": None,
        "assigned_technician_id": None,
        "language": customer.preferred_language or "unknown",
        "question": None,
        "extraction_engine": None,
        "rag_log": [],
        "faq_handoff": False,
        "urgent": False,
        "urgency_reason": None,
        "do_not_call": False,
        "human_handoff": False,
        "handoff_reason": None,
        "details": {
            "customer_id": customer.customer_id,
            "visit_id": visit.visit_id,
            "language": customer.preferred_language or "unknown",
        },
        "decision_logs": [],
        "reasoning_summary": None,
        "final_status": None,
        "final_schedule_status": None,
        "next_node": "",
    }
