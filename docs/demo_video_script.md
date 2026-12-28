# 3-minute demo video script

Record your screen (1080p, terminal + editor + browser). Total ≈ 3:00.

| Time | Screen | Narration / action |
|---|---|---|
| 0:00–0:20 | `README.md` / `docs/flow_diagram.svg` | "This is a LangGraph voice agent for a mock appliance-repair service: 10 visits tomorrow, 3 technicians, 4 waiting-list customers. It confirms visits by phone, collects details in Hindi or English, and builds tomorrow's schedule." |
| 0:20–0:45 | `src/agents/customer_graph.py` (graph build) | Show nodes: calling_agent, detail_agent, faq_agent, decision_agent, human_handoff and the conditional edges. "The three required agents plus RAG and a human handoff are wired in one stateful graph." |
| 0:45–1:20 | Terminal: `python -m src.run_day` | Run the simulation live. Point at per-call lines: case 5 rescheduled, case 1/2/4 human, case 6 escalated, case 7 cost handoff, Hindi/English confirmed. |
| 1:20–1:50 | `results/test_cases.md` | Walk through 2–3 cases: case 3 withdrawal → cancelled, case 5 full 9 AM slot → offered 11 AM → rescheduled, case 8 DNC. Mention every wrong key and no-answer is saved in `call_responses`. |
| 1:50–2:15 | `results/schedule_by_technician.txt` + `sql/schedule_by_technician.sql` | "Waiting list fills freed slots W001–W004 with one-line reasons; the UNIQUE constraint on technician/date/slot prevents double booking; cancelled/DNC visits are not on the schedule." |
| 2:15–2:35 | `results/saved_mongo_document.json` + `results/human_handoff_cases.json` | Show one transcript/extracted JSON document and the query result `{human_handoff: true}` listing the 5 cases sent to a human. |
| 2:35–2:50 | LangSmith UI (or `results/traces_status.json` if recording offline) | "Two traces: the successful Hindi confirmation / reschedule run tagged `trace:success`, and the failed invalid-key run tagged `trace:failure`. Each shows node transitions, prompts and RAG retrieval." |
| 2:50–3:00 | `docs/integration_design.svg` + `data/training_examples.jsonl` | "Integration design: REST + webhooks + outbox + DB constraints + failure handling. Ten JSONL training examples map Hindi/English replies to the structured schema. Tests: 44 passed." |

Tips: keep terminal font large (16pt+), pre-run once to warm caches, and have `python -m src.run_day` take ~2 seconds.
