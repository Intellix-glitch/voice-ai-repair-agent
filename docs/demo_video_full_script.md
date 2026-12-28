# Full demo video script (about 6 minutes)

Project folder: `C:\Projects\Voice AI Agent`
Python: 3.10+ (tested on 3.14). Run all commands from the project folder.

## 0. Pre-recording setup (do this once)

Important: the included `.env` points to a local PostgreSQL on port 5432 with password `dev`. On this machine that login fails. For the demo, use Option A (SQLite) by unsetting `DATABASE_URL`, or use a temporary PostgreSQL cluster on port 55432 with trust auth.

Open three windows side by side:
- Terminal (font 16pt or larger)
- Editor with the project open
- Browser (for LangSmith or result files)

Choose a database path:

Option A (no Docker, simplest, works offline):
```bash
# Make sure DATABASE_URL is not set, so the app uses SQLite (data/app.db)
# In .env, comment out or remove the DATABASE_URL line.
python -m src.seed
```

Option B (PostgreSQL via Docker, if Docker is installed):
```bash
docker compose up -d postgres
python -m src.seed
```

Optional: leave `TWILIO_VALIDATE_SIGNATURE=false` (or unset) so the local webhook demo works without a real Twilio signature.

Warm the caches once:
```bash
python -m src.run_day
python -m pytest -q
```

Reset the demo state before recording (so visits are fresh):
```bash
python -m src.seed
```

## 1. Scene list and timing

| Time | Screen | Action | Narration |
|---|---|---|---|
| 0:00-0:20 | README.md / docs/flow_diagram.svg | Open both files. Scroll slowly. | "This is a LangGraph voice agent for a mock appliance-repair service: 10 visits tomorrow, 3 technicians, 4 waiting-list customers. It confirms visits by phone in Hindi or English and builds tomorrow's schedule." |
| 0:20-0:50 | src/agents/customer_graph.py | Show the graph build and node names. | "The calling, detail, FAQ and decision agents, plus human handoff, are wired in one stateful graph." |
| 0:50-1:30 | Terminal: `python -m src.run_day` | Run live. Point at per-call lines. | "Case 5 rescheduled, cases 1, 2 and 4 went to a human, case 6 escalated, case 7 cost handoff, Hindi and English confirmed." |
| 1:30-1:55 | results/test_cases.md | Walk through 2-3 cases. | "Case 3 withdrew and was cancelled. Case 5 hit a full 9 AM slot and moved to 11 AM. Case 8 set do-not-call. Every wrong key and no-answer is saved in call_responses." |
| 1:55-2:15 | results/schedule_by_technician.txt + sql/schedule_by_technician.sql | Open both. | "Waiting list fills freed slots W001-W004 with one-line reasons. The unique constraint prevents double booking. Cancelled and do-not-call visits are not on the schedule." |
| 2:15-2:35 | results/saved_mongo_document.json + results/human_handoff_cases.json | Open both. | "One transcript and extracted JSON document, plus the query that lists the 5 human-handoff cases." |
| 2:35-2:50 | results/traces_status.json (or LangSmith) | Open the file or the LangSmith UI. | "Two traces: the Hindi confirmation tagged trace:success, and the invalid-key run tagged trace:failure. Each shows node transitions, prompts and RAG retrieval." |
| 2:50-3:10 | docs/integration_design.svg + data/training_examples.jsonl | Open both. | "Integration design: REST, webhooks, outbox, DB constraints, failure handling. Ten JSONL examples map Hindi and English replies to the structured schema. Tests: 44 passed." |
| 3:10-4:10 | Terminal: webhook demo (commands below) | Run the curl commands. Show TwiML replies. | "The same agents run behind Twilio webhooks. Here is a local call with no real phone." |
| 4:10-4:30 | Terminal: `python -m pytest -q` | Run tests. | "44 tests cover the cases, RAG, extraction, JSONL, DB constraints, Mongo query, webhooks, batch calls and signature validation." |
| 4:30-4:40 | Closing slide or README | Show the closing line. | "Next: one real Twilio call, SMS confirmation, and endpoint protection." |

## 2. Exact commands to run

### 2.1 Text simulation
```bash
python -m src.run_day
```
Expected output: one line per call (V001-V010), then a waiting-list and schedule summary. Runtime is about 2 seconds.

### 2.2 Tests
```bash
python -m pytest -q
```
Expected output: `44 passed`.

### 2.3 Webhook demo (no real Twilio call)
Start the service:
```bash
uvicorn src.api:app --host 127.0.0.1 --port 8000
```
In a second terminal, check health:
```bash
curl http://127.0.0.1:8000/health
```
Start a call for visit V001:
```bash
curl -X POST "http://127.0.0.1:8000/twilio/voice?visit_id=V001" -d "CallSid=DEMO001"
```
The reply is TwiML with a `<Gather>`. Press 1 to confirm (DTMF):
```bash
curl -X POST "http://127.0.0.1:8000/twilio/voice/gather?visit_id=V001&turn=1" -d "CallSid=DEMO001&Digits=1"
```
Give details by speech:
```bash
curl -X POST "http://127.0.0.1:8000/twilio/voice/gather?visit_id=V001&turn=2" \
  -d "CallSid=DEMO001&SpeechResult=AC not cooling near the bus stop 5 baje"
```
End the call status:
```bash
curl -X POST "http://127.0.0.1:8000/twilio/voice/status?visit_id=V001" \
  -d "CallSid=DEMO001&CallStatus=completed"
```
To show the no-answer path, use CallSid=DEMO002 and skip the gather step, then send `CallStatus=no-answer`.

Note: `/twilio/calls/{visit_id}` and `/twilio/calls/batch` need real Twilio credentials. Without them they return 503. Show those endpoints in the code or in tests instead.

### 2.4 Optional: LangSmith traces
Set keys in `.env`, then:
```bash
python -m src.run_day
```
Check `results/traces_status.json`. Open LangSmith and find runs `call-V009-case-normal-hi` (success) and `call-V001-case-1` or `call-V004-case-4` (failure).

## 3. On-screen steps and narration (detailed)

### 0:00-0:20 — Problem and scope
- Open `README.md` and `docs/flow_diagram.svg`.
- Narration: "This is a LangGraph voice agent for a mock appliance-repair service: 10 visits tomorrow, 3 technicians, 4 waiting-list customers. It confirms visits by phone, collects details in Hindi or English, and builds tomorrow's schedule."

### 0:20-0:50 — Graph
- Open `src/agents/customer_graph.py`. Show the node list and edges.
- Narration: "The three required agents plus RAG and a human handoff are wired in one stateful graph."

### 0:50-1:30 — Live run
- Run `python -m src.run_day`.
- Point at the per-call lines as they print.
- Narration: "Case 5 rescheduled, case 1, 2 and 4 went to a human, case 6 escalated, case 7 cost handoff, Hindi and English confirmed."

### 1:30-1:55 — Test cases
- Open `results/test_cases.md`. Scroll to cases 3, 5 and 8.
- Narration: "Case 3 withdrew and was cancelled. Case 5 hit a full 9 AM slot and moved to 11 AM. Case 8 set do-not-call. Every wrong key and no-answer is saved in call_responses."

### 1:55-2:15 — Schedule
- Open `results/schedule_by_technician.txt` and `sql/schedule_by_technician.sql`.
- Narration: "Waiting list fills freed slots W001-W004 with one-line reasons. The unique constraint prevents double booking. Cancelled and do-not-call visits are not on the schedule."

### 2:15-2:35 — Mongo records
- Open `results/saved_mongo_document.json` and `results/human_handoff_cases.json`.
- Narration: "One transcript and extracted JSON document, plus the query result that lists the 5 cases sent to a human."

### 2:35-2:50 — Traces
- Open `results/traces_status.json` or the LangSmith UI.
- Narration: "Two traces: the Hindi confirmation tagged trace:success, and the invalid-key run tagged trace:failure. Each shows node transitions, prompts and RAG retrieval."

### 2:50-3:10 — Integration and data
- Open `docs/integration_design.svg` and `data/training_examples.jsonl`.
- Narration: "Integration design: REST, webhooks, outbox, DB constraints, failure handling. Ten JSONL examples map Hindi and English replies to the structured schema. Tests: 44 passed."

### 3:10-4:10 — Webhook demo
- Run the uvicorn and curl commands from section 2.3.
- Show each TwiML reply in the terminal.
- Narration: "The same agents run behind Twilio webhooks. This local call uses no real phone. A real call needs Twilio credentials and a public HTTPS tunnel."

### 4:10-4:30 — Tests
- Run `python -m pytest -q`.
- Narration: "44 tests cover the cases, RAG, extraction, JSONL, DB constraints, Mongo query, webhooks, batch calls and signature validation."

### 4:30-4:40 — Close
- Show the README limitations section or a simple closing slide.
- Narration: "Next steps: one real Twilio call, SMS confirmation, and endpoint protection."

## 4. Tips for a clean recording
- Keep terminal font at 16pt or larger.
- Pre-run once to warm caches.
- `python -m src.run_day` takes about 2 seconds.
- If Docker is not installed, use Option A (SQLite) so the demo runs offline.
- If you want PostgreSQL on screen, use the temporary cluster commands from the project notes: port 55432, trust auth, database `repair_service`.