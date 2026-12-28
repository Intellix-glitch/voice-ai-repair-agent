"""FastAPI webhook service for Twilio Voice calls.

Run locally:
    uvicorn src.api:app --host 127.0.0.1 --port 8000

Point a Twilio phone number's Voice webhook (or an outbound call URL) at:
    https://<PUBLIC_BASE_URL>/twilio/voice?visit_id=V001
"""
from __future__ import annotations

import copy
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from sqlalchemy import delete, select
from twilio.twiml.voice_response import Gather, VoiceResponse

import src.config as config
from src import outbound, telephony
from src.agents import AgentServices, build_customer_graph, initial_state_for_call
from src.db_mongo import MongoStore, persist_call_mongo
from src.db_postgres import (
    Customer,
    FinalSchedule,
    TwilioCallSession,
    Visit,
    get_call_session,
    init_db,
    save_call_session,
    session_scope,
    update_outbound_attempt_status,
)
from src.domain import TECHNICIAN_IDS
from src.knowledge_base import KnowledgeBase
from src.schedule_board import ScheduleBoard


_session_lock = threading.RLock()


def reset_sessions() -> None:
    with _session_lock:
        session = session_scope()
        try:
            session.execute(delete(TwilioCallSession))
            session.commit()
        finally:
            session.close()


@asynccontextmanager
async def _lifespan(app: FastAPI):  # noqa: ARG001
    init_db(reset=False)
    yield


app = FastAPI(title="Voice Agent Twilio Webhook Service", version="1.0.0", lifespan=_lifespan)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _xml_response(response: VoiceResponse) -> Response:
    return Response(content=str(response), media_type="application/xml")


def _build_board(session, visit_date, state: dict[str, Any] | None = None) -> ScheduleBoard:
    board = ScheduleBoard(TECHNICIAN_IDS)
    visits = session.scalars(select(Visit).where(Visit.visit_date == visit_date)).all()
    for visit in visits:
        if visit.status == "booked":
            board.load_existing(visit.visit_id, visit.customer_id, visit.technician_id, visit.slot_id)

    finals = session.scalars(select(FinalSchedule).where(FinalSchedule.visit_date == visit_date)).all()
    for row in finals:
        if row.visit_id and board.get_for_visit(row.visit_id):
            continue
        key = row.visit_id or f"WL-{row.schedule_id}"
        board.load_existing(key, row.customer_id, row.technician_id, row.slot_id, source="final_schedule")

    if state:
        visit_id = state["visit_id"]
        customer_id = state["customer_id"]
        current = board.get_for_visit(visit_id)
        slot_id = state.get("assigned_slot_id")
        tech_id = state.get("assigned_technician_id")
        if slot_id and tech_id:
            if current and (current.slot_id != slot_id or current.technician_id != tech_id):
                board.release(visit_id)
                current = None
            if current is None:
                board.load_existing(visit_id, customer_id, tech_id, slot_id)
        elif state.get("reschedule_requested") and current:
            board.release(visit_id)
    return board


def _create_session(visit_id: str, call_sid: str) -> dict[str, Any]:
    session = session_scope()
    try:
        visit = session.get(Visit, visit_id)
        if visit is None:
            raise KeyError(f"Unknown visit_id: {visit_id}")
        visit_date = visit.visit_date
        run_id = f"twilio-{call_sid}"
        services = AgentServices(
            session_factory=session_scope,
            board=ScheduleBoard(TECHNICIAN_IDS),
            rag=KnowledgeBase.load(),
            visit_date=visit_date,
            run_id=run_id,
        )
        call = {"test_case": "twilio", "title": "Twilio live call", "visit_id": visit_id, "script": []}
        state = initial_state_for_call(call, services, session)
    finally:
        session.close()

    greeting = (
        f"Hello {state['customer_name']}, this is Home Services calling about tomorrow's repair visit for your "
        f"{state.get('appliance', 'appliance')}. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
    )
    state.update(
        {
            "interactive": True,
            "entry_node": "calling_agent",
            "invalid_keys": [],
            "greeted": True,
            "run_id": run_id,
            "transcript": [{"speaker": "agent", "text": greeting, "channel": "voice"}],
            "turn": 0,
            "last_response_xml": None,
        }
    )
    return {
        "call_sid": call_sid,
        "visit_id": visit_id,
        "phase": "ivr",
        "state": state,
        "finalized": False,
    }


def _load_session(call_sid: str) -> dict[str, Any] | None:
    session = session_scope()
    try:
        return get_call_session(session, call_sid)
    finally:
        session.close()


def _store_session(data: dict[str, Any]) -> None:
    session = session_scope()
    try:
        save_call_session(session, data)
    finally:
        session.close()


def _ensure_session(visit_id: str, call_sid: str) -> dict[str, Any]:
    with _session_lock:
        existing = _load_session(call_sid)
        if existing is not None:
            return existing
        session_data = _create_session(visit_id, call_sid)
        _store_session(session_data)
        return session_data


def _resolve_visit_id(visit_id: str | None, from_phone: str | None) -> str:
    if visit_id:
        return visit_id
    if from_phone:
        wanted = "".join(ch for ch in from_phone if ch.isdigit())[-10:]
        session = session_scope()
        try:
            for customer in session.scalars(select(Customer)).all():
                digits = "".join(ch for ch in customer.phone if ch.isdigit())
                if wanted and digits.endswith(wanted):
                    visit = session.scalars(
                        select(Visit)
                        .where(Visit.customer_id == customer.customer_id, Visit.visit_date == config.tomorrow_date())
                        .order_by(Visit.visit_id)
                    ).first()
                    if visit is not None:
                        return visit.visit_id
        finally:
            session.close()
    raise KeyError("visit_id is required (query parameter ?visit_id=V001 or a matching From phone number)")


def _invoke_turn(sess: dict[str, Any], entry: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
    state = copy.deepcopy(sess["state"])
    old_len = len(state.get("transcript") or [])
    state["script"] = [entry] if entry is not None else []
    state["cursor"] = 0
    state["interactive"] = True
    state["entry_node"] = "calling_agent" if sess["phase"] == "ivr" else "detail_agent"

    session = session_scope()
    try:
        visit = session.get(Visit, sess["visit_id"])
        if visit is None:
            raise RuntimeError(f"Visit {sess['visit_id']} no longer exists")
        visit_date = visit.visit_date
        board = _build_board(session, visit_date, state)
        services = AgentServices(
            session_factory=session_scope,
            board=board,
            rag=KnowledgeBase.load(),
            visit_date=visit_date,
            run_id=state["run_id"],
        )
        graph = build_customer_graph(services)
        invoke_config = {
            "configurable": {"thread_id": state["run_id"]},
            "run_name": f"twilio-{sess['visit_id']}-{sess['call_sid']}",
            "tags": ["twilio", "customer-call", "langgraph"],
            "metadata": {
                "run_id": state["run_id"],
                "visit_id": sess["visit_id"],
                "call_sid": sess["call_sid"],
            },
        }
        final_state = graph.invoke(state, config=invoke_config)
    finally:
        session.close()

    new_texts = [
        turn["text"]
        for turn in final_state.get("transcript", [])[old_len:]
        if turn.get("speaker") == "agent"
    ]
    sess["state"] = final_state
    if final_state.get("final_status"):
        sess["finalized"] = True
        sess["phase"] = "done"
    elif final_state.get("call_outcome") in ("confirmed", "reschedule_pending"):
        sess["phase"] = "detail"
    else:
        sess["phase"] = "ivr"
    return final_state, new_texts


def _commit_session(sess: dict[str, Any]) -> None:
    """Save the session first, then write the Mongo copy for a finished call."""
    _store_session(sess)
    if sess["finalized"]:
        persist_call_mongo(MongoStore(), sess["state"]["run_id"], sess["state"])


def _turn_from_request(request: Request) -> int | None:
    raw = (request.query_params.get("turn") or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _gather_response(texts: list[str], visit_id: str, phase: str, turn: int) -> VoiceResponse:
    response = VoiceResponse()
    gather_args = {
        "action": f"{telephony.build_public_url('/twilio/voice/gather', visit_id)}&turn={turn}",
        "method": "POST",
        "timeout": 6,
        "speech_timeout": "auto",
        "action_on_empty_result": True,
    }
    if phase == "detail":
        gather = Gather(input="speech", **gather_args)
    else:
        gather = Gather(input="dtmf speech", num_digits=1, **gather_args)
    if not texts:
        if phase == "detail":
            texts = ["Please tell me the appliance problem, a nearby landmark, and your preferred time slot."]
        else:
            texts = ["Please press 1 to confirm, 2 to cancel, or 3 to reschedule."]
    for text in texts:
        gather.say(text)
    response.append(gather)
    return response


def _final_response(texts: list[str]) -> VoiceResponse:
    response = VoiceResponse()
    for text in texts:
        response.say(text)
    if not texts:
        response.say("Thank you. Goodbye.")
    response.hangup()
    return response


def _prompt_response(sess: dict[str, Any]) -> VoiceResponse:
    next_turn = int(sess["state"].get("turn", 0)) + 1
    if sess["phase"] == "detail":
        return _gather_response([], sess["visit_id"], "detail", next_turn)
    agent_texts = [item["text"] for item in sess["state"].get("transcript", []) if item.get("speaker") == "agent"]
    prompt = agent_texts[-1] if agent_texts else "Please press 1 to confirm, 2 to cancel, or 3 to reschedule."
    return _gather_response([prompt], sess["visit_id"], "ivr", next_turn)


def _respond_and_save(sess: dict[str, Any], texts: list[str], turn: int | None) -> Response:
    """Build the Twilio reply for the processed turn, cache it, and save the session."""
    if turn is not None and turn > int(sess["state"].get("turn", 0)):
        sess["state"]["turn"] = turn
    if sess["finalized"]:
        response = _final_response(texts)
    else:
        next_turn = int(sess["state"].get("turn", 0)) + 1
        response = _gather_response(texts, sess["visit_id"], sess["phase"], next_turn)
    sess["state"]["last_response_xml"] = str(response)
    _commit_session(sess)
    return _xml_response(response)


async def _read_form(request: Request) -> dict[str, str]:
    form = await request.form()
    params = {str(key): str(value) for key, value in form.items()}
    if telephony.signature_validation_enabled():
        token = telephony.twilio_auth_token()
        if not token:
            raise HTTPException(status_code=503, detail="TWILIO_AUTH_TOKEN is required for signature validation")
        signature = request.headers.get("X-Twilio-Signature", "")
        query = f"?{request.url.query}" if request.url.query else ""
        url = f"{telephony.public_base_url()}{request.url.path}{query}"
        if not telephony.validate_twilio_signature(url, params, signature, token):
            raise HTTPException(status_code=403, detail="Invalid Twilio signature")
    return params


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
@app.get("/health")
def health() -> dict[str, Any]:
    db_url = config.database_url()
    if "@" in db_url:
        db_url = db_url.split("@", 1)[1]
    elif "///" in db_url:
        db_url = db_url.split("///", 1)[0] + "///..."
    return {
        "status": "ok",
        "database": db_url,
        "twilio_configured": telephony.twilio_configured(),
        "public_base_url": telephony.public_base_url(),
    }


@app.post("/twilio/calls/batch")
def start_outbound_batch(visit_date: str | None = None, max_attempts: int | None = None) -> dict[str, Any]:
    try:
        target_date = date.fromisoformat(visit_date) if visit_date else config.tomorrow_date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid visit_date: {visit_date}") from exc
    if max_attempts is not None and max_attempts < 1:
        raise HTTPException(status_code=400, detail="max_attempts must be at least 1")
    try:
        result = outbound.start_outbound_batch(target_date, max_attempts)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    for item in result["results"]:
        if item["status"] == "called" and item.get("call_sid"):
            _ensure_session(item["visit_id"], item["call_sid"])
    return result


@app.post("/twilio/calls/{visit_id}")
def start_outbound_call(visit_id: str, to_phone: str | None = None) -> dict[str, Any]:
    session = session_scope()
    try:
        visit = session.get(Visit, visit_id)
        if visit is None:
            raise HTTPException(status_code=404, detail=f"Unknown visit_id: {visit_id}")
        customer = session.get(Customer, visit.customer_id)
        if customer is None:
            raise HTTPException(status_code=404, detail=f"Unknown customer for visit {visit_id}")
        if customer.do_not_call:
            raise HTTPException(status_code=409, detail="Customer is on the do-not-call list")
        if to_phone is None:
            to_phone = customer.phone
    finally:
        session.close()
    if not telephony.normalize_phone(to_phone):
        raise HTTPException(status_code=400, detail=f"Invalid to_phone: {to_phone}")
    try:
        result = telephony.start_outbound_call(to_phone, visit_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    call_sid = result.get("call_sid")
    if call_sid:
        _ensure_session(visit_id, call_sid)
    return result


@app.post("/twilio/voice")
async def twilio_voice(request: Request, visit_id: str | None = None) -> Response:
    params = await _read_form(request)
    call_sid = params.get("CallSid") or f"local-{uuid.uuid4().hex[:8]}"
    try:
        resolved_visit_id = _resolve_visit_id(visit_id or params.get("visit_id"), params.get("From"))
        sess = _ensure_session(resolved_visit_id, call_sid)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if sess["finalized"]:
        return _xml_response(_final_response(["This call has already been completed. Thank you."]))
    return _xml_response(_prompt_response(sess))


@app.post("/twilio/voice/gather")
async def twilio_gather(request: Request, visit_id: str | None = None) -> Response:
    params = await _read_form(request)
    call_sid = params.get("CallSid") or ""
    digits = (params.get("Digits") or "").strip()
    speech = (params.get("SpeechResult") or "").strip()
    turn = _turn_from_request(request)

    with _session_lock:
        sess = _load_session(call_sid) if call_sid else None
        if sess is None:
            resolved = visit_id or params.get("visit_id")
            if not resolved:
                raise HTTPException(status_code=404, detail="Unknown call session; send CallSid or ?visit_id=")
            try:
                sess = _ensure_session(resolved, call_sid or f"local-{uuid.uuid4().hex[:8]}")
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

        if turn is not None and turn <= int(sess["state"].get("turn", 0)):
            # Twilio retry of a turn that is already handled: replay the same reply.
            cached = sess["state"].get("last_response_xml")
            if cached:
                return Response(content=cached, media_type="application/xml")
            return _xml_response(_prompt_response(sess))

        if sess["finalized"]:
            return _xml_response(_final_response(["This call has already been completed. Thank you."]))

        if not digits and not speech:
            if sess["phase"] == "ivr":
                _, new_texts = _invoke_turn(sess, {"type": "no_answer"})
            else:
                _, new_texts = _invoke_turn(sess, None)
            return _respond_and_save(sess, new_texts, turn)

        if sess["phase"] == "detail":
            if not speech:
                next_turn = int(sess["state"].get("turn", 0)) + 1
                return _xml_response(_gather_response([], sess["visit_id"], "detail", next_turn))
            entry: dict[str, Any] = {"type": "text", "channel": "speech", "text": speech}
        else:
            if digits:
                entry = {"type": "dtmf", "key": digits[:1]}
            else:
                entry = {"type": "text", "channel": "speech", "text": speech}

        _, new_texts = _invoke_turn(sess, entry)
        return _respond_and_save(sess, new_texts, turn)


@app.post("/twilio/voice/status")
async def twilio_status(request: Request, visit_id: str | None = None) -> Response:
    params = await _read_form(request)
    call_sid = params.get("CallSid") or f"local-{uuid.uuid4().hex[:8]}"
    call_status = (params.get("CallStatus") or "").strip().lower()
    if call_status:
        session = session_scope()
        try:
            update_outbound_attempt_status(session, call_sid, call_status)
        finally:
            session.close()
    with _session_lock:
        sess = _load_session(call_sid)
        if sess is None:
            resolved = visit_id or params.get("visit_id")
            if not resolved:
                return Response(status_code=204)
            try:
                sess = _ensure_session(resolved, call_sid)
            except KeyError:
                return Response(status_code=204)
        terminal = ("no-answer", "busy", "failed", "canceled", "completed")
        if not sess["finalized"] and call_status in terminal:
            if sess["phase"] == "ivr" and (
                call_status in ("no-answer", "busy", "failed", "canceled")
                or int(sess["state"].get("attempt_no", 0)) == 0
            ):
                _invoke_turn(sess, {"type": "no_answer"})
            else:
                _invoke_turn(sess, None)
            _commit_session(sess)
    return Response(status_code=204)
