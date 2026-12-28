"""MongoDB layer for unstructured data: call transcripts, extracted JSON and
agent decision logs.

Uses a real MongoDB when reachable (MONGO_MODE=auto/mongo) and falls back to a
small JSON-file store implementing the same minimal find/insert API, so the
demo and tests run even without a MongoDB server.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from bson import ObjectId

import src.config as config

TRANSCRIPTS = "call_transcripts"
DECISION_LOGS = "agent_decision_logs"


def mask_phone(phone: str) -> str:
    digits = [c for c in phone if c.isdigit()]
    if len(digits) <= 4:
        return "****"
    return "******" + "".join(digits[-4:])


def _matches(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, expected in query.items():
        value = doc.get(key)
        if isinstance(expected, dict):
            for op, operand in expected.items():
                if op == "$in" and value not in operand:
                    return False
                if op == "$ne" and value == operand:
                    return False
            continue
        if value != expected:
            return False
    return True


class _JsonCollection:
    def __init__(self, store: "JsonBackend", name: str):
        self.store = store
        self.name = name

    @property
    def docs(self) -> list[dict[str, Any]]:
        return self.store.data.setdefault(self.name, [])

    def insert_many(self, docs: list[dict[str, Any]]) -> list[str]:
        ids = []
        with self.store.lock:
            for doc in docs:
                doc = dict(doc)
                if "_id" not in doc:
                    oid = ObjectId()
                    doc["_id"] = str(oid)
                elif isinstance(doc["_id"], ObjectId):
                    doc["_id"] = str(doc["_id"])
                self.docs.append(doc)
                ids.append(str(doc["_id"]))
            self.store.flush()
        return ids

    def insert_one(self, doc: dict[str, Any]) -> str:
        return self.insert_many([doc])[0]

    def delete_many(self, query: dict[str, Any]) -> int:
        with self.store.lock:
            before = len(self.docs)
            self.store.data[self.name] = [d for d in self.docs if not _matches(d, query)]
            self.store.flush()
            return before - len(self.store.data[self.name])

    def find(self, query: dict[str, Any] | None = None, projection: dict[str, int] | None = None) -> list[dict[str, Any]]:
        query = query or {}
        out = []
        with self.store.lock:
            for doc in self.docs:
                if not _matches(doc, query):
                    continue
                if projection:
                    keep = {k for k, v in projection.items() if v and k != "_id"}
                    item = {k: doc.get(k) for k in keep}
                    if projection.get("_id", 1) and "_id" in doc:
                        item["_id"] = doc["_id"]
                    out.append(item)
                else:
                    out.append(dict(doc))
        return out


class JsonBackend:
    """Thread-safe JSON-file fallback with a tiny subset of the PyMongo API."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.data: dict[str, list[dict[str, Any]]] = {}
        if path.exists():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.data = {}

    def flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    def __getitem__(self, name: str) -> _JsonCollection:
        return _JsonCollection(self, name)


class MongoStore:
    """Facade exposing the same operations for real MongoDB and the JSON fallback."""

    def __init__(self, uri: str | None = None, db_name: str | None = None, mode: str | None = None, fallback_path: Path | None = None):
        self.uri = uri or config.mongo_uri()
        self.db_name = db_name or config.mongo_db()
        self.mode = (mode or config.mongo_mode()).lower()
        self.fallback_path = fallback_path or config.mongo_fallback_path()
        self.backend = "json"
        self.db = None
        self.client = None
        self._fallback: JsonBackend | None = None

        if self.mode != "json":
            try:
                from pymongo import MongoClient

                client = MongoClient(self.uri, serverSelectionTimeoutMS=1500)
                client.admin.command("ping")
                self.client = client
                self.db = client[self.db_name]
                self.backend = "mongo"
            except Exception:
                if self.mode == "mongo":
                    raise
                self.backend = "json"
        if self.backend == "json":
            self._fallback = JsonBackend(self.fallback_path)

    # -- generic helpers ---------------------------------------------------- #
    def _coll(self, name: str):
        return self.db[name] if self.backend == "mongo" else self._fallback[name]

    def insert_many(self, collection: str, docs: list[dict[str, Any]]) -> list[str]:
        if not docs:
            return []
        if self.backend == "mongo":
            result = self._coll(collection).insert_many(docs)
            return [str(x) for x in result.inserted_ids]
        return self._coll(collection).insert_many(docs)

    def insert_one(self, collection: str, doc: dict[str, Any]) -> str:
        return self.insert_many(collection, [doc])[0]

    def delete_all(self, collection: str) -> None:
        self._coll(collection).delete_many({})

    def find(self, collection: str, query: dict[str, Any] | None = None, projection: dict[str, int] | None = None) -> list[dict[str, Any]]:
        docs = self._coll(collection).find(query or {}, projection)
        out = []
        for d in docs:
            item = dict(d)
            if isinstance(item.get("_id"), ObjectId):
                item["_id"] = str(item["_id"])
            out.append(item)
        return out

    def find_one(self, collection: str, query: dict[str, Any]) -> dict[str, Any] | None:
        docs = self.find(collection, query)
        return docs[0] if docs else None

    def human_handoff_cases(self, run_id: str) -> list[dict[str, Any]]:
        """The Mongo query required by the assignment: cases sent to a human."""
        return self.find(
            DECISION_LOGS,
            {"run_id": run_id, "human_handoff": True},
            {
                "_id": 0,
                "customer_id": 1,
                "visit_id": 1,
                "decision_type": 1,
                "decision": 1,
                "reason": 1,
                "handoff_reason": 1,
                "slot_id": 1,
                "technician_id": 1,
            },
        )


def utcnow() -> datetime:
    return datetime.utcnow()


def persist_call_mongo(mongo: "MongoStore", run_id: str, state: dict[str, Any]) -> None:
    """Save one call transcript and its decision logs to MongoDB."""
    now = utcnow().isoformat(timespec="seconds")
    mongo.insert_one(
        TRANSCRIPTS,
        {
            "run_id": run_id,
            "customer_id": state["customer_id"],
            "visit_id": state["visit_id"],
            "customer_name": state.get("customer_name"),
            "phone_masked": mask_phone(state.get("phone", "")),
            "test_case": state.get("test_case"),
            "test_case_title": state.get("test_case_title"),
            "call_outcome": state.get("call_outcome"),
            "final_status": state.get("final_status"),
            "human_handoff": bool(state.get("human_handoff")),
            "handoff_reason": state.get("handoff_reason"),
            "urgent": bool(state.get("urgent")),
            "do_not_call": bool(state.get("do_not_call")),
            "language": state.get("language"),
            "extracted_json": state.get("details"),
            "transcript": state.get("transcript", []),
            "rag_interactions": state.get("rag_log", []),
            "decision_reason": state.get("reasoning_summary"),
            "created_at": now,
        },
    )
    logs = []
    for log in state.get("decision_logs", []):
        logs.append(
            {
                **log,
                "run_id": run_id,
                "customer_id": log.get("customer_id") or state["customer_id"],
                "visit_id": log.get("visit_id") or state["visit_id"],
                "created_at": now,
            }
        )
    if logs:
        mongo.insert_many(DECISION_LOGS, logs)
