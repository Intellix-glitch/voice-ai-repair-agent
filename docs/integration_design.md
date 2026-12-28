# Integration design — voice agent ↔ existing booking platform (one page)

**Goal:** plug the confirmation-call agent into the repair company's existing booking platform without changing the platform's system of record. The booking platform stays the source of truth for customers, bookings, technicians and slots; our service adds calling, extraction, decision logs and handoffs.

**Diagram:** [integration_design.svg](integration_design.svg)

```
┌──────────────────────┐    REST (HMAC, idempotent)     ┌───────────────────────────┐
│  Booking platform    │◄──────────────────────────────►│  Voice-agent service      │
│  (system of record)  ├── webhooks: booking.confirmed ─┤  (FastAPI + worker queue) │
│  bookings/slots/CRM  │   cancelled/rescheduled         │  LangGraph + LangChain    │
└──────────────────────┘                                └───────┬───────────┬───────┘
                                                                 │           │
                             ┌───────────────────────────────────┘           └─────────────────────────┐
                             ▼                                                                         ▼
                 ┌───────────────────────┐   outbound call + DTMF/speech/status webhooks   ┌──────────────────────┐
                 │ Telephony (Twilio /   │◄───────────────────────────────────────────────►│ PostgreSQL (SQLite   │
                 │ Exotel)               │                                                  │ in demo)             │
                 └───────────────────────┘                                                  │ customers, visits,   │
                                                                                            │ technicians,         │
                                                                                            │ waiting_list,        │
                                                                                            │ call_responses,      │
                                                                                            │ final_schedule       │
                                                                                            └──────────────────────┘
                                                      MongoDB: call_transcripts, extracted_json, agent_decision_logs
                                                      LangSmith: traces (success + failure), sampled + PII-scrubbed
```

## APIs

**Booking platform → voice-agent service (pull / commands)**

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/call-batches` `{visit_date, mode}` | Load tomorrow's booked visits + waiting list, start outbound confirmation batch; returns `batch_id` (idempotency key = `visit_date` + batch type) |
| `GET` | `/api/v1/visits?date=YYYY-MM-DD` | Fallback pull of booked visits, customers, technicians |
| `GET` | `/api/v1/waiting-list?date=...` | Fallback pull of waiting-list customers |
| `POST` | `/api/v1/human-handoffs/{id}/resolve` `{action, new_slot?}` | Human resolves a queued case; re-enters scheduling |
| `POST` | `/api/v1/dnc` `{phone, reason}` | Sync do-not-call list (also enforced before every dial) |

**Voice-agent service → booking platform (writes back)**

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/bookings/{booking_id}/confirm` | Customer pressed 1 and details collected; body includes `details`, `call_id`, `idempotency_key` |
| `POST` | `/bookings/{booking_id}/reschedule` `{slot_id, technician_id?}` | New slot from customer; platform validates and locks the slot |
| `POST` | `/bookings/{booking_id}/cancel` `{reason}` | Press 2, withdrawal, no valid response or DNC |
| `POST` | `/bookings/{booking_id}/hold` / `/release` | Short-lived hold while the customer is choosing a slot |
| `POST` | `/waiting-list/{entry_id}/schedule` `{slot_id, technician_id}` | Decision agent fills a freed slot |
| `POST` | `/technicians/{id}/slots/{slot}/{date}/lock` | Optional pre-check; final guard is the platform's slot lock |
| `POST` | `/customers/{id}/dnc` | Persist do-not-call flag in CRM |

**Telephony → voice-agent service (webhooks, inbound)**

| Webhook | Payload (trimmed) | Handling |
|---|---|---|
| `call.status` | `call_id, visit_id, state` (queued/ringing/answered/no_answer/busy/failed/completed) | Drives call state machine; `no_answer` saved as a response and queued for human callback |
| `call.dtmf` | `call_id, digits, timestamp` | Routed to `calling_agent` (1/2/3/other → retry max 2 then handoff) |
| `call.speech` | `call_id, transcript, language, confidence` | Routed to `detail_agent` / `faq_agent`; low confidence → ask to repeat then human |
| `call.recording` | `call_id, recording_url` | Stored with consent flag; retention policy applied |

**Voice-agent → booking platform / CRM (webhooks, outbound):** `booking.confirmed`, `booking.cancelled`, `booking.rescheduled`, `booking.scheduled_from_waitlist`, `human_handoff.created`, `customer.dnc_updated`. Each event carries `event_id`, `occurred_at`, `run_id` and an HMAC-SHA256 signature (`X-Signature`), retried with exponential backoff (1m, 5m, 30m, 2h, 6h) and a dead-letter queue after 5 attempts.

## Database tables

**PostgreSQL (operational, transactional, constrained):**

| Table | Key columns / constraints | Role |
|---|---|---|
| `customers` | PK `customer_id`; `phone`, `address`, `preferred_language`, `do_not_call` | Local projection of CRM customers; DNC flag mirrored at call time |
| `technicians` | PK `technician_id`; `skills`, `active` | Capacity source: 3 technicians |
| `visits` | PK `visit_id`; FK customer/technician; `visit_date`, `slot_id`, `status`; UNIQUE `(technician_id, visit_date, slot_id)` | Tomorrow's booked visits + final call outcome |
| `waiting_list` | PK `waiting_id`; `preferred_slot`, `priority`, `status`, `assigned_slot_id`, `assigned_technician_id` | Queue for freed slots |
| `call_responses` | `visit_id`, `attempt_no`, `channel`, `dtmf_key`, `message_text`, `response_status`, `final_call_outcome`, `human_handoff`, `handoff_reason` | Every customer response, including wrong key and no answer |
| `final_schedule` | `schedule_id`; FK visit/customer/technician; `visit_date`, `slot_id`, `status`, `reason`; **UNIQUE `(technician_id, visit_date, slot_id)`** | Source of truth for tomorrow's schedule; DB refuses any double booking |

**MongoDB (documents, flexible schema, high write volume):**

| Collection | Shape | Role |
|---|---|---|
| `call_transcripts` | `{run_id, customer_id, visit_id, phone_masked, call_outcome, transcript[], extracted_json{}, rag_interactions[], human_handoff, created_at}` | Full conversation transcript + structured extraction + RAG logs |
| `agent_decision_logs` | `{run_id, decision_type, customer_id, visit_id, technician_id, slot_id, decision, reason, human_handoff, handoff_reason, created_at}` | One-line reason for every schedule, waiting-list and handoff decision; queried for human queue |

**Why each store:** PostgreSQL handles relational, strongly consistent, constrained data (slot uniqueness, foreign keys, joins for schedule/CRM sync, reporting SQL). MongoDB handles nested/variable documents — transcripts of different lengths, evolving extracted JSON, and append-only agent decision logs — without schema migrations, and makes "find all human handoffs for this run" a simple indexed query.

## Failure handling

| Failure | Behaviour |
|---|---|
| Duplicate trigger / retry of batch or webhook | Idempotency key (`visit_date + mode`, `event_id`, `call_id + step`) prevents a second call or second write |
| Telephony webhook lost / delayed | Worker polls call status after timeout; reconcile with `call.status`; unknown outcome → human callback queue, never auto-reschedule twice |
| Customer does not answer | Max 2–3 attempts across the day, then saved `no_answer` + human callback; never calls after a DNC flag |
| DB slot conflict (`UniqueViolation`) | Transaction rolls back, slot released, case marked `needs_human` with reason "slot already booked"; customer offered an alternative only by a human |
| LLM timeout / bad JSON | LangChain structured-output validation error → retry once → fall back to deterministic NLU rules (`src/nlu.py`); if still unclear, human handoff |
| LLM/RAG hallucination risk | Answer only from retrieved FAQ text; low retrieval score → "not in FAQ" + human |
| Telephony disconnect mid-call | Partial transcript saved; resume from last completed state if the customer is called again, else human callback |
| Booking-platform API down | Outbox pattern: decisions committed locally with `sync_status=pending`, retried with backoff; outbox DLQ alerts on-call; `final_schedule` remains authoritative for tomorrow |
| Urgent safety complaint (burning smell etc.) | Immediate safety script, slot held, `escalated_human` row and high-priority human queue entry; never left as a routine visit |
| DNC / consent | Checked before dial and before waiting-list scheduling; DNC request cancels the visit, updates CRM, blocks future batches |
| PII / secrets | Phone numbers masked in Mongo docs (`phone_masked`), API keys in secret manager (`.env` excluded from git), transcripts encrypted and retention-limited |
| Observability | LangSmith traces tagged `trace:success` / `trace:failure`; run_id propagated through logs, Mongo docs and outbox events |
