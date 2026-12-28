# Agent flow diagram

Rendered image: [flow_diagram.svg](flow_diagram.svg) · Mermaid source below (GitHub renders it inline).

```mermaid
flowchart TD
    S([START: booked visit]) --> C[Calling agent<br/>IVR: Press 1 confirm / 2 cancel / 3 reschedule]
    C -->|Press 1 confirmed<br/>Press 3 reschedule| D[Detail agent<br/>ask problem, landmark, preferred slot<br/>NLU → structured JSON]
    C -->|Press 2 cancel| DEC[Decision agent<br/>per customer: schedule row, visit status,<br/>save all call responses]
    C -->|No answer / invalid key twice| DEC

    D -->|question| F[FAQ / RAG agent<br/>FAQ + price list retrieval]
    F -->|grounded answer, no handoff needed| D
    F -->|FAQ miss OR needs human<br/>e.g. exact repair cost| DEC

    D -->|still collecting details| D
    D -->|complete details<br/>confirmed / rescheduled| DEC
    D -->|urgent safety issue<br/>burning smell, smoke, spark| DEC
    D -->|unclear slot after one clarification| DEC
    D -->|do not call request| DEC

    DEC -->|human_handoff=True| H[Human handoff node<br/>append human queue log to MongoDB]
    DEC -->|handled without handoff| E([END])
    H --> E

    subgraph BATCH [Decision agent — daily batch after all 10 calls]
      B1[Fill freed / free slots from waiting list<br/>priority order, preferred slot or next available] --> B2[Build human handoff queue<br/>one-line reason per case]
      B2 --> B3[Run SQL: tomorrow's schedule by technician<br/>write decision logs to MongoDB]
    end

    E -.-> BATCH
```

## Node responsibilities

| Node | Input | Output / side effects |
|---|---|---|
| `calling_agent` | `script` (DTMF / no-answer simulation) | Re-prompts on wrong key (max 2 attempts), releases slot on cancel / unconfirmed, saves every turn in `customer_turns` |
| `detail_agent` | Customer free text/speech (EN / HI / Hinglish) | LangChain structured output `ExtractedDetails` JSON; checks DNC, urgent, cancellation/contradiction, slot availability; asks for missing fields |
| `faq_agent` | Customer question | Retrieves FAQ/price-list entry; if not covered says so; flags `needs_human` for cost/urgent/late entries |
| `decision_agent` (node) | Final state of one call | Inserts `final_schedule` row (UNIQUE technician/date/slot), updates `visits.status`, writes every response to `call_responses` |
| `human_handoff` | `handoff_reason` | Writes `decision_type: human_handoff` document to MongoDB `agent_decision_logs` |
| `run_daily_decision` (batch) | Board occupancy + waiting list + all call states | Schedules waiting-list customers into freed slots, builds human queue, runs schedule SQL query, logs reasons |

## State (LangGraph `CustomerState`)

`script`, `cursor`, `transcript`, `customer_turns`, `call_outcome`, `problem`, `landmark`, `preferred_slot`, `assigned_slot_id`, `assigned_technician_id`, `human_handoff`, `handoff_reason`, `urgent`, `do_not_call`, `rag_log`, `details`, `decision_logs`, `final_status` — each node reads/updates its slice and returns conditional routing via `next_node`.
