"""Mock data: 10 visits booked for tomorrow, 3 technicians, 4 waiting-list customers."""
from __future__ import annotations

from sqlalchemy.orm import Session

import src.config as config
from src.db_postgres import (
    Customer,
    Technician,
    Visit,
    WaitingListEntry,
    init_db,
    session_scope,
)
from src.domain import TECHNICIANS

MOCK_CUSTOMERS = [
    ("C001", "Ananya Sharma", "+91-9876500001", "12, Rose Villa, Andheri West", "en"),
    ("C002", "Vikram Mehta", "+91-9876500002", "B-402, Lake View, Powai", "en"),
    ("C003", "Priya Nair", "+91-9876500003", "7, Sea Breeze, Bandra West", "en"),
    ("C004", "Suresh Rao", "+91-9876500004", "Flat 3A, Green Park, Thane", "en"),
    ("C005", "Neha Kulkarni", "+91-9876500005", "21, Sai Residency, Vikhroli", "en"),
    ("C006", "Farhan Khan", "+91-9876500006", "8, Crescent Heights, Andheri East", "en"),
    ("C007", "Lakshmi Menon", "+91-9876500007", "14, Tulsi Apartments, Chembur", "en"),
    ("C008", "Rohit Verma", "+91-9876500008", "5, Palm Grove, Navi Mumbai", "en"),
    ("C009", "Kavita Joshi", "+91-9876500009", "9, Shanti Niketan, Powai", "hi"),
    ("C010", "Amit Patel", "+91-9876500010", "18, Harmony Towers, Bandra East", "en"),
    ("C011", "Meera Nair", "+91-9876500011", "3, Hill Road, Bandra West", "en"),
    ("C012", "Arjun Desai", "+91-9876500012", "6, Palm Court, Andheri East", "en"),
    ("C013", "Kavya Iyer", "+91-9876500013", "10, Lake Homes, Powai", "en"),
    ("C014", "Rohan Gupta", "+91-9876500014", "2, River View, Thane", "en"),
]

MOCK_VISITS = [
    # visit_id, customer_id, technician_id, slot_id, appliance
    ("V001", "C001", "T01", "S1", "refrigerator"),
    ("V002", "C002", "T01", "S2", "AC"),
    ("V003", "C003", "T01", "S3", "washing machine"),
    ("V004", "C004", "T01", "S4", "geyser"),
    ("V005", "C005", "T02", "S2", "washing machine"),
    ("V006", "C006", "T02", "S1", "washing machine"),
    ("V007", "C007", "T02", "S3", "microwave oven"),
    ("V008", "C008", "T03", "S3", "AC"),
    ("V009", "C009", "T03", "S1", "refrigerator"),
    ("V010", "C010", "T02", "S4", "microwave oven"),
]

MOCK_WAITING_LIST = [
    # waiting_id, customer_id, appliance, problem, preferred_slot, priority
    ("W001", "C011", "AC", "AC not cooling", "S1", 1),
    ("W002", "C012", "washing machine", "washing machine not spinning", "S1", 2),
    ("W003", "C013", "refrigerator", "refrigerator water leak", "S3", 3),
    ("W004", "C014", "geyser", "geyser leaking water", "S2", 4),
]


def seed_all(session: Session | None = None) -> None:
    own_session = session is None
    session = session or session_scope()
    visit_date = config.tomorrow_date()
    try:
        for tech in TECHNICIANS:
            session.add(Technician(**tech))
        for cid, name, phone, address, lang in MOCK_CUSTOMERS:
            session.add(Customer(customer_id=cid, name=name, phone=phone, address=address, preferred_language=lang))
        session.flush()
        for vid, cid, tid, slot, appliance in MOCK_VISITS:
            session.add(
                Visit(
                    visit_id=vid,
                    customer_id=cid,
                    technician_id=tid,
                    visit_date=visit_date,
                    slot_id=slot,
                    appliance=appliance,
                    status="booked",
                )
            )
        for wid, cid, appliance, problem, preferred, priority in MOCK_WAITING_LIST:
            session.add(
                WaitingListEntry(
                    waiting_id=wid,
                    customer_id=cid,
                    appliance=appliance,
                    problem=problem,
                    preferred_slot=preferred,
                    priority=priority,
                    status="waiting",
                )
            )
        session.commit()
    finally:
        if own_session:
            session.close()


if __name__ == "__main__":
    init_db(reset=True)
    seed_all()
    print(f"Seeded mock data for {config.tomorrow_date().isoformat()} in {config.database_url()}")
