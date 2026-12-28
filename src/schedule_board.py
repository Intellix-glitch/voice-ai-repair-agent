"""In-memory projection of tomorrow's technician-slot occupancy.

Used by the calling/detail agents to check availability and to reserve a slot
for a customer as soon as they accept it. The Decision agent persists final
assignments to PostgreSQL (final_schedule), whose UNIQUE constraint is the
ultimate guard against double booking.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.domain import SLOTS, SLOT_BY_ID, TECHNICIAN_IDS


@dataclass
class Assignment:
    slot_id: str
    technician_id: str
    customer_id: str
    visit_id: str | None
    source: str = "visit"

    def to_dict(self) -> dict:
        return {
            "slot_id": self.slot_id,
            "technician_id": self.technician_id,
            "customer_id": self.customer_id,
            "visit_id": self.visit_id,
            "source": self.source,
        }


class ScheduleBoard:
    def __init__(self, technician_ids: list[str] | None = None):
        self.technician_ids = list(technician_ids or TECHNICIAN_IDS)
        self.slot_ids = [s["slot_id"] for s in SLOTS]
        self._occ: dict[str, dict[str, Assignment]] = {sid: {} for sid in self.slot_ids}
        self._by_visit: dict[str, Assignment] = {}
        self._by_customer: dict[str, Assignment] = {}

    # ------------------------------------------------------------------ #
    # Loading / inspection
    # ------------------------------------------------------------------ #
    def load_existing(self, visit_id: str, customer_id: str, technician_id: str, slot_id: str, source: str = "visit") -> Assignment:
        assignment = Assignment(slot_id, technician_id, customer_id, visit_id, source)
        self._occ[slot_id][technician_id] = assignment
        self._by_visit[visit_id] = assignment
        self._by_customer[customer_id] = assignment
        return assignment

    def get_for_visit(self, visit_id: str) -> Assignment | None:
        return self._by_visit.get(visit_id)

    def get_for_customer(self, customer_id: str) -> Assignment | None:
        return self._by_customer.get(customer_id)

    def is_full(self, slot_id: str) -> bool:
        return len(self._occ[slot_id]) >= len(self.technician_ids)

    def free_slots(self) -> list[str]:
        return [sid for sid in self.slot_ids if not self.is_full(sid)]

    def free_slot_labels(self) -> str:
        return ", ".join(SLOT_BY_ID[sid]["label"] for sid in self.free_slots())

    def next_free_slot(self) -> str | None:
        free = self.free_slots()
        return free[0] if free else None

    # ------------------------------------------------------------------ #
    # Mutations
    # ------------------------------------------------------------------ #
    def release(self, visit_id: str) -> Assignment | None:
        assignment = self._by_visit.pop(visit_id, None)
        if assignment:
            self._occ[assignment.slot_id].pop(assignment.technician_id, None)
            if self._by_customer.get(assignment.customer_id) is assignment:
                self._by_customer.pop(assignment.customer_id, None)
        return assignment

    def release_customer(self, customer_id: str) -> Assignment | None:
        assignment = self._by_customer.get(customer_id)
        if assignment:
            self._occ[assignment.slot_id].pop(assignment.technician_id, None)
            if assignment.visit_id and self._by_visit.get(assignment.visit_id) is assignment:
                self._by_visit.pop(assignment.visit_id, None)
            self._by_customer.pop(customer_id, None)
        return assignment

    def assign(self, customer_id: str, slot_id: str, visit_id: str | None = None, source: str = "visit") -> Assignment | None:
        """Reserve the first free technician in the slot, or return None if full."""
        if self.is_full(slot_id):
            return None
        technician_id = next(t for t in self.technician_ids if t not in self._occ[slot_id])
        assignment = Assignment(slot_id, technician_id, customer_id, visit_id, source)
        self._occ[slot_id][technician_id] = assignment
        if visit_id:
            self._by_visit[visit_id] = assignment
        self._by_customer[customer_id] = assignment
        return assignment

    # ------------------------------------------------------------------ #
    # Debug / snapshots
    # ------------------------------------------------------------------ #
    def snapshot(self) -> dict:
        return {
            sid: {
                tech: {
                    "customer_id": a.customer_id,
                    "visit_id": a.visit_id,
                    "source": a.source,
                }
                for tech, a in techs.items()
            }
            for sid, techs in self._occ.items()
        }
