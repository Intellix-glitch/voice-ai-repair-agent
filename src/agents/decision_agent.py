"""Decision agent: daily batch phase.

The per-customer decision_agent node already schedules confirmed/rescheduled
visits. This batch step:
  1. fills freed/free slots from the waiting list (priority order),
  2. builds the human handoff queue with one-line reasons,
  3. runs the SQL query "tomorrow's schedule by technician",
  4. writes one-line decision logs for every choice to MongoDB.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.db_mongo import DECISION_LOGS, MongoStore
from src.db_postgres import (
    Customer,
    FinalSchedule,
    Technician,
    WaitingListEntry,
    get_waiting_list,
    schedule_by_technician_rows,
)
from src.domain import SLOT_BY_ID


def run_daily_decision(
    session: Session,
    board,
    visit_date: date,
    run_id: str,
    mongo: MongoStore,
    call_states: list[dict[str, Any]],
) -> dict[str, Any]:
    batch_logs: list[dict[str, Any]] = []
    waiting_results: list[dict[str, Any]] = []

    # 1. Fill freed slots from the waiting list, highest priority first.
    waiting_entries = get_waiting_list(session)
    for entry in waiting_entries:
        customer = session.get(Customer, entry.customer_id)
        preferred_label = SLOT_BY_ID[entry.preferred_slot]["label"]
        if customer and customer.do_not_call:
            reason = "Customer is on the do-not-call list — skipped for waiting-list scheduling"
            batch_logs.append(_log("waiting_list_fill", entry.customer_id, None, None, None, "skipped_do_not_call", reason))
            waiting_results.append({"waiting_id": entry.waiting_id, "customer_id": entry.customer_id, "assigned": False, "reason": reason})
            continue

        if not board.is_full(entry.preferred_slot):
            chosen_slot = entry.preferred_slot
        else:
            chosen_slot = board.next_free_slot()

        if chosen_slot is None:
            reason = f"Preferred slot {preferred_label} is full and no other slot is free — remains on waiting list"
            entry.status = "waiting"
            session.commit()
            batch_logs.append(_log("waiting_list_fill", entry.customer_id, None, None, None, "remains_waiting", reason))
            waiting_results.append({"waiting_id": entry.waiting_id, "customer_id": entry.customer_id, "assigned": False, "reason": reason})
            continue

        assignment = board.assign(entry.customer_id, chosen_slot, visit_id=None, source="waiting_list")
        if assignment is None:
            reason = f"Could not reserve {SLOT_BY_ID[chosen_slot]['label']} — remains on waiting list"
            batch_logs.append(_log("waiting_list_fill", entry.customer_id, None, None, None, "remains_waiting", reason))
            waiting_results.append({"waiting_id": entry.waiting_id, "customer_id": entry.customer_id, "assigned": False, "reason": reason})
            continue

        technician = session.get(Technician, assignment.technician_id)
        tech_name = technician.name if technician else assignment.technician_id
        chosen_label = SLOT_BY_ID[chosen_slot]["label"]
        if chosen_slot == entry.preferred_slot:
            reason = (
                f"Preferred slot {chosen_label} is free — waiting-list priority {entry.priority} assigned to {tech_name}"
            )
        else:
            reason = (
                f"Preferred slot {preferred_label} was full — next available {chosen_label} assigned to {tech_name}"
            )
        try:
            session.add(
                FinalSchedule(
                    visit_id=None,
                    customer_id=entry.customer_id,
                    technician_id=assignment.technician_id,
                    visit_date=visit_date,
                    slot_id=chosen_slot,
                    status="scheduled_from_waitlist",
                    reason=reason,
                )
            )
            session.commit()
        except IntegrityError:
            session.rollback()
            board.release_customer(entry.customer_id)
            reason = f"Slot conflict on {chosen_label} with {tech_name} — customer stays on the waiting list"
            batch_logs.append(_log("waiting_list_fill", entry.customer_id, None, None, None, "slot_conflict", reason))
            waiting_results.append({"waiting_id": entry.waiting_id, "customer_id": entry.customer_id, "assigned": False, "reason": reason})
            continue

        entry.status = "scheduled"
        entry.assigned_slot_id = chosen_slot
        entry.assigned_technician_id = assignment.technician_id
        session.commit()
        batch_logs.append(
            _log(
                "waiting_list_fill",
                entry.customer_id,
                assignment.visit_id,
                assignment.technician_id,
                chosen_slot,
                "scheduled_from_waitlist",
                reason,
                extra={"waiting_id": entry.waiting_id, "priority": entry.priority},
            )
        )
        waiting_results.append(
            {
                "waiting_id": entry.waiting_id,
                "customer_id": entry.customer_id,
                "customer_name": customer.name if customer else None,
                "assigned": True,
                "slot_id": chosen_slot,
                "slot_label": chosen_label,
                "technician_id": assignment.technician_id,
                "technician_name": tech_name,
                "reason": reason,
            }
        )

    if batch_logs:
        now = _utcnow_iso()
        mongo.insert_many(DECISION_LOGS, [{**log, "run_id": run_id, "created_at": now} for log in batch_logs])

    # 2. Human handoff queue.
    human_queue = []
    for state in call_states:
        if state.get("human_handoff"):
            human_queue.append(
                {
                    "customer_id": state["customer_id"],
                    "customer_name": state.get("customer_name"),
                    "visit_id": state["visit_id"],
                    "call_outcome": state.get("call_outcome"),
                    "final_status": state.get("final_status"),
                    "urgent": bool(state.get("urgent")),
                    "reason": state.get("handoff_reason"),
                }
            )

    # 3. Tomorrow's schedule by technician (SQL).
    schedule_rows = schedule_by_technician_rows(session, visit_date)

    return {
        "waiting_list": waiting_results,
        "human_queue": human_queue,
        "schedule_rows": schedule_rows,
        "batch_logs": batch_logs,
    }


def _log(
    decision_type: str,
    customer_id: str | None,
    visit_id: str | None,
    technician_id: str | None,
    slot_id: str | None,
    decision: str,
    reason: str,
    extra: dict | None = None,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "decision_type": decision_type,
        "customer_id": customer_id,
        "visit_id": visit_id,
        "technician_id": technician_id,
        "slot_id": slot_id,
        "decision": decision,
        "reason": reason,
        "human_handoff": False,
        "handoff_reason": None,
    }
    if extra:
        doc.update(extra)
    return doc


def _utcnow_iso() -> str:
    from src.db_mongo import utcnow

    return utcnow().isoformat(timespec="seconds")
