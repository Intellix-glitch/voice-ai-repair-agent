"""Run the full text simulation for tomorrow's 10 visits and write results/."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any

import src.config as config
from src.agents import AgentServices, build_customer_graph, initial_state_for_call, run_daily_decision
from src.db_mongo import DECISION_LOGS, TRANSCRIPTS, MongoStore, persist_call_mongo
from src.db_postgres import Visit, get_visits_for_date, init_db, session_scope, technician_slot_duplicates
from src.domain import TECHNICIAN_IDS
from src.knowledge_base import KnowledgeBase
from src.schedule_board import ScheduleBoard
from src.seed import seed_all
from src.simulate import SIMULATED_CALLS


def configure_langsmith() -> bool:
    """Enable LangSmith tracing when a key is configured. Returns True if enabled."""
    return config.configure_langsmith_env()


def _trace_tags(test_case: str) -> list[str]:
    success_cases = {"5", "normal-hi", "normal-en"}
    failure_cases = {"1", "2", "4", "7"}
    if test_case in success_cases:
        return ["trace:success"]
    if test_case in failure_cases:
        return ["trace:failure"]
    return ["trace:handled"]


def run_day(reset: bool = True, write_outputs: bool = True, verbose: bool = True) -> dict[str, Any]:
    visit_date = config.tomorrow_date()
    run_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    init_db(reset=reset)
    if reset:
        seed_all()

    langsmith_enabled = configure_langsmith()

    session = session_scope()
    try:
        visits = get_visits_for_date(session, visit_date)
        board = ScheduleBoard(TECHNICIAN_IDS)
        for visit in visits:
            if visit.status == "booked":
                board.load_existing(visit.visit_id, visit.customer_id, visit.technician_id, visit.slot_id)
    finally:
        session.close()

    services = AgentServices(
        session_factory=session_scope,
        board=board,
        rag=KnowledgeBase.load(),
        visit_date=visit_date,
        run_id=run_id,
    )
    mongo = MongoStore()
    for coll in (TRANSCRIPTS, DECISION_LOGS):
        mongo.delete_all(coll)

    graph = build_customer_graph(services)
    call_states: list[dict[str, Any]] = []
    trace_records: list[dict[str, Any]] = []

    for call in SIMULATED_CALLS:
        session = session_scope()
        try:
            initial = initial_state_for_call(call, services, session)
        finally:
            session.close()

        invoke_config = {
            "configurable": {"thread_id": f"{run_id}-{call['visit_id']}"},
            "run_name": f"call-{call['visit_id']}-case-{call['test_case']}",
            "tags": _trace_tags(call["test_case"]) + ["customer-call", "langgraph"],
            "metadata": {
                "run_id": run_id,
                "test_case": call["test_case"],
                "customer_id": call["customer_id"],
                "visit_id": call["visit_id"],
            },
        }
        final_state = graph.invoke(initial, config=invoke_config)
        call_states.append(final_state)
        trace_records.append(
            {
                "run_name": invoke_config["run_name"],
                "thread_id": invoke_config["configurable"]["thread_id"],
                "test_case": call["test_case"],
                "customer_id": call["customer_id"],
                "visit_id": call["visit_id"],
                "tags": invoke_config["tags"],
                "langsmith_enabled": langsmith_enabled,
            }
        )
        persist_call_mongo(mongo, run_id, final_state)
        if verbose:
            print(
                f"[call {call['visit_id']}] case={call['test_case']:<9} outcome={final_state.get('call_outcome'):<16} "
                f"final={final_state.get('final_status')} handoff={bool(final_state.get('human_handoff'))}"
            )

    session = session_scope()
    try:
        batch = run_daily_decision(session, board, visit_date, run_id, mongo, call_states)
        duplicates = technician_slot_duplicates(session, visit_date)
    finally:
        session.close()

    human_cases = mongo.human_handoff_cases(run_id)
    saved_doc = mongo.find_one(TRANSCRIPTS, {"run_id": run_id, "test_case": "4"}) or mongo.find_one(
        TRANSCRIPTS, {"run_id": run_id}
    )

    llm_provider = config.llm_provider() if config.llm_enabled() else None
    result = {
        "run_id": run_id,
        "visit_date": visit_date.isoformat(),
        "database_url": config.database_url().split("///")[0] + "///...",
        "mongo_backend": mongo.backend,
        "langsmith_enabled": langsmith_enabled,
        "langsmith_project": config.langsmith_project() if langsmith_enabled else None,
        "llm_provider": llm_provider,
        "llm_model": config.llm_model(llm_provider) if llm_provider else None,
        "extraction_engine": config.llm_engine_name(llm_provider) if llm_provider else "offline_nlu",
        "call_states": call_states,
        "batch": batch,
        "human_cases": human_cases,
        "saved_mongo_document": saved_doc,
        "technician_slot_duplicates": duplicates,
        "traces": trace_records,
    }

    if write_outputs:
        _write_outputs(result, mongo)
    if verbose:
        llm_label = (
            f"{llm_provider}/{config.llm_model(llm_provider)}" if llm_provider else "offline_nlu"
        )
        print(
            f"\nDone. run_id={run_id} visit_date={visit_date.isoformat()} "
            f"mongo={mongo.backend} llm={llm_label} langsmith={'on' if langsmith_enabled else 'off'} "
            f"double_bookings={len(duplicates)}"
        )
        print(f"Schedule rows: {len(batch['schedule_rows'])}, waiting-list scheduled: "
              f"{sum(1 for w in batch['waiting_list'] if w['assigned'])}, human queue: {len(batch['human_queue'])}")
    return result


def _write_outputs(result: dict[str, Any], mongo: MongoStore | None = None) -> None:
    results_dir = config.RESULTS_DIR
    results_dir.mkdir(parents=True, exist_ok=True)

    (results_dir / "test_cases.md").write_text(_render_test_cases_md(result), encoding="utf-8")
    (results_dir / "schedule_by_technician.txt").write_text(_render_schedule_txt(result), encoding="utf-8")
    (results_dir / "human_handoff_cases.json").write_text(
        json.dumps(result["human_cases"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (results_dir / "saved_mongo_document.json").write_text(
        json.dumps(result["saved_mongo_document"], ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    project = result.get("langsmith_project")
    (results_dir / "traces_status.json").write_text(
        json.dumps(
            {
                "langsmith_enabled": result["langsmith_enabled"],
                "langsmith_project": project,
                "note": (
                    f"Traces were uploaded to LangSmith project '{project}'. Open the project and "
                    "filter by tags trace:success and trace:failure."
                    if result["langsmith_enabled"]
                    else "LANGSMITH_API_KEY is not set, so no remote traces were uploaded. "
                         "Each run below is tagged success/failure; set the key and re-run to share them."
                ),
                "traces": result["traces"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    summary = {
        "run_id": result["run_id"],
        "visit_date": result["visit_date"],
        "mongo_backend": result["mongo_backend"],
        "extraction_engine": result["extraction_engine"],
        "llm_provider": result.get("llm_provider"),
        "llm_model": result.get("llm_model"),
        "langsmith_enabled": result["langsmith_enabled"],
        "langsmith_project": result.get("langsmith_project"),
        "technician_slot_duplicates": result["technician_slot_duplicates"],
        "calls": [
            {
                "test_case": s.get("test_case"),
                "title": s.get("test_case_title"),
                "customer_id": s["customer_id"],
                "visit_id": s["visit_id"],
                "call_outcome": s.get("call_outcome"),
                "final_status": s.get("final_status"),
                "human_handoff": bool(s.get("human_handoff")),
                "handoff_reason": s.get("handoff_reason"),
                "assigned_slot_id": s.get("assigned_slot_id"),
                "assigned_technician_id": s.get("assigned_technician_id"),
                "decision_reason": s.get("reasoning_summary"),
                "details": s.get("details"),
            }
            for s in result["call_states"]
        ],
        "waiting_list": result["batch"]["waiting_list"],
        "human_queue": result["batch"]["human_queue"],
        "schedule_rows": result["batch"]["schedule_rows"],
        "human_handoff_case_count": len(result["human_cases"]),
    }
    (results_dir / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


CASE_ORDER = ["1", "2", "3", "4", "5", "6", "7", "8", "normal-hi", "normal-en"]


def _render_test_cases_md(result: dict[str, Any]) -> str:
    states_by_case = {s.get("test_case"): s for s in result["call_states"]}
    lines = [
        "# Test case results",
        "",
        f"Run `{result['run_id']}` · visit date `{result['visit_date']}` · extraction engine `{result['extraction_engine']}` · Mongo backend `{result['mongo_backend']}`",
        "",
        "| Case | Customer behaviour | Customer | Outcome | Handoff | One-line reason |",
        "|---|---|---|---|---|---|",
    ]
    for case in CASE_ORDER:
        s = states_by_case.get(case)
        if not s:
            continue
        title = s.get("test_case_title") or ""
        lines.append(
            f"| {case} | {title} | {s['customer_id']} | `{s.get('call_outcome')}` (schedule: `{s.get('final_status')}`) | "
            f"{'Yes' if s.get('human_handoff') else 'No'} | {str(s.get('handoff_reason') or s.get('reasoning_summary') or '').replace('|', '/')} |"
        )
    lines.append("")

    for case in CASE_ORDER:
        s = states_by_case.get(case)
        if not s:
            continue
        lines += [
            f"## Case {case} — {s.get('test_case_title')}",
            "",
            f"- **Customer:** {s['customer_id']} {s.get('customer_name')} · **Visit:** {s['visit_id']} · **Script:** {json.dumps(s.get('script'), ensure_ascii=False)}",
            f"- **Outcome:** `call_outcome={s.get('call_outcome')}` · `final_status={s.get('final_status')}`",
            f"- **Human handoff:** {'Yes' if s.get('human_handoff') else 'No'}"
            + (f" — {s.get('handoff_reason')}" if s.get("handoff_reason") else ""),
            f"- **Decision reason:** {s.get('reasoning_summary')}",
            f"- **Slot / technician:** {s.get('assigned_slot_id')} / {s.get('assigned_technician_id')}",
            "",
            "**Transcript**",
            "",
        ]
        for turn in s.get("transcript", []):
            speaker = turn["speaker"].capitalize()
            channel = f" ({turn.get('channel')})" if turn.get("channel") else ""
            lines.append(f"- **{speaker}**{channel}: {turn['text']}")
        if s.get("rag_log"):
            lines += ["", "**RAG lookups**", "", "```json", json.dumps(s["rag_log"], ensure_ascii=False, indent=2), "```"]
        lines += [
            "",
            "**Saved call responses**",
            "",
            "```json",
            json.dumps(s.get("customer_turns", []), ensure_ascii=False, indent=2),
            "```",
            "",
            "**Structured JSON (extracted_json)**",
            "",
            "```json",
            json.dumps(s.get("details", {}), ensure_ascii=False, indent=2),
            "```",
            "",
        ]

    lines += ["## Waiting list fill decisions", ""]
    for w in result["batch"]["waiting_list"]:
        mark = "assigned" if w["assigned"] else "not assigned"
        lines.append(f"- {w['waiting_id']} / {w['customer_id']} ({w.get('customer_name')}): **{mark}** — {w['reason']}")
    lines += ["", "## Human handoff queue", ""]
    for h in result["batch"]["human_queue"]:
        urgent = " · **URGENT**" if h.get("urgent") else ""
        lines.append(f"- {h['customer_id']} ({h.get('customer_name')}) · `{h.get('call_outcome')}`{urgent} — {h['reason']}")
    lines.append("")
    return "\n".join(lines)


def _render_schedule_txt(result: dict[str, Any]) -> str:
    rows = result["batch"]["schedule_rows"]
    lines = [
        f"Tomorrow's schedule by technician — visit date {result['visit_date']}",
        f"Query: sql/schedule_by_technician.sql | rows: {len(rows)} | duplicate technician slots: {len(result['technician_slot_duplicates'])}",
        "",
    ]
    current = None
    for row in rows:
        tech = f"{row['technician_name']} ({row['technician_id']})"
        if tech != current:
            current = tech
            lines.append(f"== {tech} ==")
        visit_id = row["visit_id"] or "(waiting list)"
        lines.append(
            f"  {row['slot_window']} [{row['slot_id']}]  visit={visit_id}  customer={row['customer_id']} {row['customer_name']}  "
            f"status={row['status']}  reason={row['reason']}"
        )
        lines.append(f"      phone={row['phone']}  address={row['address']}")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    run_day(reset=True, write_outputs=True, verbose=True)
