"""Shared domain constants for the mock repair-service scenario."""
from __future__ import annotations

SLOTS = [
    {"slot_id": "S1", "label": "09:00-11:00", "start": "09:00", "end": "11:00"},
    {"slot_id": "S2", "label": "11:00-13:00", "start": "11:00", "end": "13:00"},
    {"slot_id": "S3", "label": "14:00-16:00", "start": "14:00", "end": "16:00"},
    {"slot_id": "S4", "label": "16:00-18:00", "start": "16:00", "end": "18:00"},
]
SLOT_IDS = [s["slot_id"] for s in SLOTS]
SLOT_BY_ID = {s["slot_id"]: s for s in SLOTS}

TECHNICIAN_IDS = ["T01", "T02", "T03"]

TECHNICIANS = [
    {"technician_id": "T01", "name": "Ravi Kumar", "phone": "+91-9000000001", "skills": "AC, refrigerator, microwave", "active": True},
    {"technician_id": "T02", "name": "Imran Shaikh", "phone": "+91-9000000002", "skills": "washing machine, geyser, refrigerator", "active": True},
    {"technician_id": "T03", "name": "Sunita Patil", "phone": "+91-9000000003", "skills": "AC, washing machine, microwave", "active": True},
]

MAX_INVALID_KEY_ATTEMPTS = 2
