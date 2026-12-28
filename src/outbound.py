"""Batch outbound calling for all booked visits on one date.

Each batch run places at most one new attempt per eligible visit. Attempts are
stored in PostgreSQL, so a later batch run retries only visits that still need
a call and stops at the retry limit.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import src.config as config
from src import telephony
from src.db_postgres import (
    Customer,
    count_outbound_attempts,
    get_visits_for_date,
    record_outbound_attempt,
    session_scope,
)


def start_outbound_batch(visit_date: date, max_attempts: int | None = None) -> dict[str, Any]:
    limit = max_attempts if max_attempts is not None else config.outbound_max_attempts()
    missing = telephony.missing_settings(require_from=True)
    if missing:
        raise RuntimeError("Missing Twilio settings: " + ", ".join(missing))

    results: list[dict[str, Any]] = []
    session = session_scope()
    try:
        for visit in get_visits_for_date(session, visit_date):
            if visit.status != "booked":
                continue
            customer = session.get(Customer, visit.customer_id)
            attempts_used = count_outbound_attempts(session, visit.visit_id)
            item: dict[str, Any] = {
                "visit_id": visit.visit_id,
                "customer_id": visit.customer_id,
                "attempt_no": attempts_used,
                "call_sid": None,
            }
            if customer is None or customer.do_not_call:
                item["status"] = "skipped_do_not_call"
                results.append(item)
                continue
            if attempts_used >= limit:
                item["status"] = "retry_limit_reached"
                results.append(item)
                continue

            call = telephony.start_outbound_call(customer.phone, visit.visit_id)
            attempt_no = attempts_used + 1
            record_outbound_attempt(
                session,
                visit_id=visit.visit_id,
                customer_id=customer.customer_id,
                attempt_no=attempt_no,
                call_sid=call.get("call_sid"),
            )
            item.update(
                {
                    "status": "called",
                    "attempt_no": attempt_no,
                    "call_sid": call.get("call_sid"),
                }
            )
            results.append(item)
    finally:
        session.close()

    return {
        "visit_date": visit_date.isoformat(),
        "max_attempts": limit,
        "called": sum(1 for r in results if r["status"] == "called"),
        "skipped_do_not_call": sum(1 for r in results if r["status"] == "skipped_do_not_call"),
        "retry_limit_reached": sum(1 for r in results if r["status"] == "retry_limit_reached"),
        "results": results,
    }
