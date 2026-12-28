"""PostgreSQL (SQLAlchemy) layer: customers, technicians, visits, waiting list,
call responses and the final schedule.

The same SQLAlchemy models run against PostgreSQL (set DATABASE_URL) or the
bundled SQLite demo database when no server is configured.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

import src.config as config
from src.domain import SLOT_IDS


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customers"

    customer_id = Column(String(10), primary_key=True)
    name = Column(String(120), nullable=False)
    phone = Column(String(20), nullable=False)
    address = Column(String(255), nullable=False)
    preferred_language = Column(String(10), nullable=False, default="en")
    do_not_call = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)


class Technician(Base):
    __tablename__ = "technicians"

    technician_id = Column(String(10), primary_key=True)
    name = Column(String(120), nullable=False)
    phone = Column(String(20), nullable=False)
    skills = Column(String(255), nullable=False)
    active = Column(Boolean, nullable=False, default=True)


class Visit(Base):
    __tablename__ = "visits"

    visit_id = Column(String(12), primary_key=True)
    customer_id = Column(String(10), ForeignKey("customers.customer_id"), nullable=False)
    technician_id = Column(String(10), ForeignKey("technicians.technician_id"), nullable=False)
    visit_date = Column(Date, nullable=False)
    slot_id = Column(String(2), nullable=False)
    appliance = Column(String(120), nullable=False)
    status = Column(String(32), nullable=False, default="booked")
    notes = Column(Text)
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    # A technician can hold at most one visit per date + slot.
    __table_args__ = (
        UniqueConstraint("technician_id", "visit_date", "slot_id", name="uq_visit_technician_slot"),
    )


class WaitingListEntry(Base):
    __tablename__ = "waiting_list"

    waiting_id = Column(String(10), primary_key=True)
    customer_id = Column(String(10), ForeignKey("customers.customer_id"), nullable=False)
    appliance = Column(String(120), nullable=False)
    problem = Column(String(255), nullable=False)
    preferred_slot = Column(String(2), nullable=False)
    priority = Column(Integer, nullable=False, default=100)
    status = Column(String(24), nullable=False, default="waiting")
    assigned_slot_id = Column(String(2))
    assigned_technician_id = Column(String(10))
    added_at = Column(DateTime, nullable=False, default=datetime.now)


class CallResponse(Base):
    __tablename__ = "call_responses"

    response_id = Column(Integer, primary_key=True, autoincrement=True)
    visit_id = Column(String(12), ForeignKey("visits.visit_id"), nullable=False)
    customer_id = Column(String(10), ForeignKey("customers.customer_id"), nullable=False)
    attempt_no = Column(Integer, nullable=False)
    channel = Column(String(12), nullable=False)  # dtmf | text | speech | no_answer
    dtmf_key = Column(String(2))
    message_text = Column(Text)
    response_status = Column(String(32), nullable=False)  # invalid_key | key_accepted | no_answer | free_text
    final_call_outcome = Column(String(32), nullable=False)
    human_handoff = Column(Boolean, nullable=False, default=False)
    handoff_reason = Column(Text)
    recorded_at = Column(DateTime, nullable=False, default=datetime.now)


class FinalSchedule(Base):
    __tablename__ = "final_schedule"

    schedule_id = Column(Integer, primary_key=True, autoincrement=True)
    visit_id = Column(String(12), ForeignKey("visits.visit_id"))  # NULL for waiting-list bookings
    customer_id = Column(String(10), ForeignKey("customers.customer_id"), nullable=False)
    technician_id = Column(String(10), ForeignKey("technicians.technician_id"), nullable=False)
    visit_date = Column(Date, nullable=False)
    slot_id = Column(String(2), nullable=False)
    status = Column(String(32), nullable=False, default="scheduled")  # scheduled | escalated_human | scheduled_from_waitlist
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    # Hard guarantee: the same technician slot can never be booked twice.
    __table_args__ = (
        UniqueConstraint("technician_id", "visit_date", "slot_id", name="uq_final_schedule_technician_slot"),
    )


class TwilioCallSession(Base):
    __tablename__ = "twilio_call_sessions"

    call_sid = Column(String(64), primary_key=True)
    visit_id = Column(String(12), ForeignKey("visits.visit_id"), nullable=False)
    phase = Column(String(16), nullable=False, default="ivr")
    finalized = Column(Boolean, nullable=False, default=False)
    state_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now)


class OutboundCallAttempt(Base):
    __tablename__ = "outbound_call_attempts"

    attempt_id = Column(Integer, primary_key=True, autoincrement=True)
    visit_id = Column(String(12), ForeignKey("visits.visit_id"), nullable=False)
    customer_id = Column(String(10), ForeignKey("customers.customer_id"), nullable=False)
    attempt_no = Column(Integer, nullable=False)
    call_sid = Column(String(64))
    status = Column(String(24), nullable=False, default="initiated")
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now)

    __table_args__ = (
        UniqueConstraint("visit_id", "attempt_no", name="uq_outbound_attempt_visit_no"),
    )


_engine = None
_SessionFactory: sessionmaker | None = None


def init_db(reset: bool = False) -> None:
    """Create (or reset) all tables for the configured database URL."""
    global _engine, _SessionFactory
    if _engine is not None:
        _engine.dispose()
    _engine = create_engine(config.database_url(), future=True)
    if reset:
        Base.metadata.drop_all(_engine)
    Base.metadata.create_all(_engine)
    _SessionFactory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)


def session_scope() -> Session:
    if _SessionFactory is None:
        init_db(reset=False)
    assert _SessionFactory is not None
    return _SessionFactory()


# --------------------------------------------------------------------------- #
# Repository helpers
# --------------------------------------------------------------------------- #
def get_visits_for_date(session: Session, visit_date: date) -> list[Visit]:
    return list(session.scalars(select(Visit).where(Visit.visit_date == visit_date).order_by(Visit.visit_id)))


def get_waiting_list(session: Session) -> list[WaitingListEntry]:
    return list(
        session.scalars(
            select(WaitingListEntry)
            .where(WaitingListEntry.status == "waiting")
            .order_by(WaitingListEntry.priority, WaitingListEntry.waiting_id)
        )
    )


def mark_do_not_call(session: Session, customer_id: str) -> None:
    customer = session.get(Customer, customer_id)
    if customer:
        customer.do_not_call = True
        session.commit()


def schedule_by_technician_rows(session: Session, visit_date: date) -> list[dict[str, Any]]:
    """Run sql/schedule_by_technician.sql and return dict rows."""
    query = (config.SQL_DIR / "schedule_by_technician.sql").read_text(encoding="utf-8")
    rows = session.execute(text(query), {"visit_date": visit_date}).mappings().all()
    return [dict(r) for r in rows]


def technician_slot_duplicates(session: Session, visit_date: date) -> list[tuple]:
    rows = session.execute(
        text(
            "SELECT technician_id, slot_id, COUNT(*) AS c FROM final_schedule "
            "WHERE visit_date = :visit_date GROUP BY technician_id, slot_id HAVING COUNT(*) > 1"
        ),
        {"visit_date": visit_date},
    ).all()
    return [tuple(r) for r in rows]


def _apply_call_session(row: TwilioCallSession, data: dict[str, Any], now: datetime) -> None:
    row.visit_id = data["visit_id"]
    row.phase = data["phase"]
    row.finalized = bool(data["finalized"])
    row.state_json = json.dumps(data["state"], ensure_ascii=False)
    row.updated_at = now


def get_call_session(session: Session, call_sid: str) -> dict[str, Any] | None:
    row = session.get(TwilioCallSession, call_sid)
    if row is None:
        return None
    return {
        "call_sid": row.call_sid,
        "visit_id": row.visit_id,
        "phase": row.phase,
        "finalized": bool(row.finalized),
        "state": json.loads(row.state_json),
    }


def save_call_session(session: Session, data: dict[str, Any]) -> None:
    now = datetime.now()
    row = session.get(TwilioCallSession, data["call_sid"])
    if row is None:
        row = TwilioCallSession(call_sid=data["call_sid"], created_at=now)
        session.add(row)
    _apply_call_session(row, data, now)
    try:
        session.commit()
    except IntegrityError:
        # Another worker created the same call_sid first; update that row instead.
        session.rollback()
        row = session.get(TwilioCallSession, data["call_sid"])
        if row is None:
            raise
        _apply_call_session(row, data, now)
        session.commit()


def count_outbound_attempts(session: Session, visit_id: str) -> int:
    count = session.scalar(
        select(func.count()).select_from(OutboundCallAttempt).where(OutboundCallAttempt.visit_id == visit_id)
    )
    return int(count or 0)


def record_outbound_attempt(
    session: Session,
    visit_id: str,
    customer_id: str,
    attempt_no: int,
    call_sid: str | None,
) -> OutboundCallAttempt:
    now = datetime.now()
    attempt = OutboundCallAttempt(
        visit_id=visit_id,
        customer_id=customer_id,
        attempt_no=attempt_no,
        call_sid=call_sid,
        status="initiated",
        created_at=now,
        updated_at=now,
    )
    session.add(attempt)
    session.commit()
    return attempt


def update_outbound_attempt_status(session: Session, call_sid: str, status: str) -> None:
    if not call_sid or not status:
        return
    attempt = session.scalars(select(OutboundCallAttempt).where(OutboundCallAttempt.call_sid == call_sid)).first()
    if attempt is None:
        return
    attempt.status = status[:24]
    attempt.updated_at = datetime.now()
    session.commit()


def reset_runtime_status(session: Session) -> None:
    """Safety helper for tests: nothing persisted across runs when reset=True."""
    session.execute(text("DELETE FROM final_schedule"))
    session.commit()


__all__ = [
    "Base", "Customer", "Technician", "Visit", "WaitingListEntry", "CallResponse", "FinalSchedule",
    "TwilioCallSession", "OutboundCallAttempt", "init_db", "session_scope", "get_call_session",
    "save_call_session", "count_outbound_attempts", "record_outbound_attempt",
    "update_outbound_attempt_status", "SLOT_IDS",
]
