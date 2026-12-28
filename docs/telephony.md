# Twilio telephony and FastAPI webhook service

`src/api.py` wraps the existing LangGraph agents in a FastAPI webhook service for Twilio Voice. The simulation in `src/run_day.py` is unchanged.

## Start the service

```bash
pip install -r requirements.txt
uvicorn src.api:app --host 127.0.0.1 --port 8000
```

Health check: `curl http://127.0.0.1:8000/health`

## Twilio keys in `.env`

```bash
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_FROM_NUMBER=+1...
PUBLIC_BASE_URL=https://your-public-url
TWILIO_VALIDATE_SIGNATURE=false
```

Use the full HTTPS URL from a tunnel such as ngrok (`ngrok http 8000`) for `PUBLIC_BASE_URL`. Twilio must be able to reach this URL. Twilio trial accounts can call only verified numbers.

In the Twilio Console → Phone Numbers → your number → Voice configuration, set the webhook for **A call comes in** (HTTP POST) to:

```text
https://<PUBLIC_BASE_URL>/twilio/voice?visit_id=V001
```

Use the visit you want to test (`V001`–`V010`) in the query string. Alternatively, omit `visit_id` and let the service match the caller's `From` phone number to a booked visit for tomorrow.

Place an outbound call through Twilio:

```bash
curl -X POST http://127.0.0.1:8000/twilio/calls/V001
```

This needs all Twilio settings above. Without them the endpoint returns `503` with the missing variable names.

The call goes to the phone number stored for the visit's customer. To call your own number without changing the database, pass `to_phone` (URL-encode the leading `+` as `%2B` if your shell needs it):

```bash
curl -X POST "http://127.0.0.1:8000/twilio/calls/V001?to_phone=+919876500123"
```

If `to_phone` is absent, the stored customer phone is used. An empty or invalid value returns `400`. The visit still uses its own customer record for IVR state and results. A Twilio trial account can call only phone numbers verified in the Twilio Console (Phone Numbers → Verified Caller IDs, up to 5 numbers).

Call all booked visits for a date in one batch:

```bash
curl -X POST "http://127.0.0.1:8000/twilio/calls/batch"
curl -X POST "http://127.0.0.1:8000/twilio/calls/batch?visit_date=2026-12-27&max_attempts=2"
```

A batch run calls each visit that is still `booked`, skips customers on the do-not-call list, and places at most one new attempt per visit. Attempts are saved in `outbound_call_attempts` with the attempt number, Twilio `CallSid` and status. Run the batch again to retry unanswered calls. Each visit stops at `max_attempts` (query parameter, or `OUTBOUND_MAX_ATTEMPTS`, default `3`). The call status webhook updates the attempt status.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Service and configuration status |
| `POST` | `/twilio/voice?visit_id=V001` | Twilio Voice webhook: greeting and first `<Gather>` |
| `POST` | `/twilio/voice/gather` | One customer DTMF/speech turn through the LangGraph agents |
| `POST` | `/twilio/voice/status` | Twilio call status callback; saves no-answer/busy/failed as `no_answer` handoff |
| `POST` | `/twilio/calls/batch` | Place outbound calls for all booked visits of a date (`visit_date`, `max_attempts`) |
| `POST` | `/twilio/calls/{visit_id}` | Place an outbound Twilio Voice call |

The webhook flow supports:
- Press 1/2/3, wrong keys (max 2 attempts then human handoff), free text at the menu
- Speech details extraction (English, Hindi, Hinglish) with multi-turn missing-field prompts
- FAQ/RAG, urgent safety escalation, do-not-call, cancellation and slot reschedule
- Saving every response to PostgreSQL and transcript/decision logs to MongoDB
- The same unique technician-slot constraint, so a slot cannot be booked twice

Active call sessions are stored in PostgreSQL in the `twilio_call_sessions` table (SQLite in local tests). Each webhook loads the session by `CallSid`, updates it, and saves it back. A server restart or a Twilio webhook retry resumes the same call state instead of losing it. The table is created by `init_db` or `sql/schema_postgres.sql`.

Each `<Gather>` action URL carries a `turn` number. When Twilio retries a request for a turn that is already handled, the service does not process it again. It returns the saved TwiML reply from that turn.

## Where a real call saves its result

PostgreSQL (database `repair_service`):
- `call_responses`: one row for each customer response in the call.
- `final_schedule`: the confirmed or scheduled slot with technician and reason. A row is added when the call confirms or schedules the visit.
- `visits`: the final visit status, such as `confirmed`, `cancelled` or `no_answer`.

```bash
psql "postgresql://postgres:dev@localhost:5432/repair_service" \
  -c "select * from call_responses where visit_id = 'V001' order by response_id" \
  -c "select * from final_schedule where visit_id = 'V001'" \
  -c "select visit_id, status from visits where visit_id = 'V001'"
```

MongoDB (database `voice_agent`):
- `call_transcripts`: one document for each finished call. It holds the `transcript`, the extracted details (`extracted_json`) and the outcome.
- `agent_decision_logs`: one document for each agent decision, such as a schedule change or a hand-off to a person.

```bash
mongosh "mongodb://127.0.0.1:27017/voice_agent" --quiet --eval '
db.call_transcripts.find({ visit_id: "V001", test_case: "twilio" }).sort({ created_at: -1 }).limit(1);
db.agent_decision_logs.find({ visit_id: "V001" }).sort({ created_at: -1 });
'
```

Replace `V001` with the visit you called. A real Twilio call sets `test_case` to `twilio`. The transcript and decision logs are saved to `data/mongo_fallback.json` when MongoDB is not reachable.

## Signature validation

Set `TWILIO_VALIDATE_SIGNATURE=true` in production. The service then checks `X-Twilio-Signature` against `TWILIO_AUTH_TOKEN` and `PUBLIC_BASE_URL`. The public URL, path and query string must match the URL configured in Twilio exactly.

## Local test

The test suite covers the webhook flow without real Twilio calls:

```bash
python -m pytest -q tests/test_webhook.py
```
