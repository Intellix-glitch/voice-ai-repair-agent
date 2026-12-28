"""RAG, NLU and JSONL checks."""
from __future__ import annotations

import json
from pathlib import Path

from src.knowledge_base import KnowledgeBase
from src.models import ExtractedDetails
from src.nlu import extract_details

ROOT = Path(__file__).resolve().parents[1]


def test_rag_grounded_answer():
    kb = KnowledgeBase.load()
    res = kb.answer("What is the inspection fee?", use_llm=False)
    assert res["grounded"] is True
    assert res["needs_human"] is False
    assert "299" in res["answer"]


def test_rag_price_list_question():
    kb = KnowledgeBase.load()
    res = kb.answer("What are your AC service charges?", use_llm=False)
    assert res["grounded"] is True
    assert "599" in res["answer"]


def test_rag_cost_question_requires_human():
    kb = KnowledgeBase.load()
    res = kb.answer("How much will the repair cost?", use_llm=False)
    assert res["grounded"] is True
    assert res["needs_human"] is True
    assert res["source_ids"] == ["faq-exact-cost"]


def test_rag_unknown_question_says_not_known_and_hands_off():
    kb = KnowledgeBase.load()
    res = kb.answer("Do you offer a student discount?", use_llm=False)
    assert res["grounded"] is False
    assert res["needs_human"] is True
    assert "don't have that information" in res["answer"].lower()


def test_rag_unknown_laptop_repair_question():
    kb = KnowledgeBase.load()
    res = kb.answer("Do you repair laptops?", use_llm=False)
    assert res["grounded"] is False
    assert res["needs_human"] is True


def test_extraction_english():
    d = extract_details("The AC is not cooling. Landmark is near the community gate. Preferably around 3 pm.", "C1", "V1")
    assert d.language == "en"
    assert d.appliance_problem == "AC not cooling"
    assert d.address_landmark == "near the community gate"
    assert d.preferred_slot == "S3"
    assert d.preferred_slot_confidence == "high"


def test_extraction_hindi():
    d = extract_details("फ्रिज ठंडा नहीं कर रहा है। घर के पास वाली दुकान के सामने है। सुबह का समय ठीक है।", "C2", "V2")
    assert d.language == "hi"
    assert d.appliance_problem == "refrigerator not cooling"
    assert "के सामने" in d.address_landmark
    assert d.preferred_slot == "S1"


def test_extraction_hinglish_vague_and_urgent_and_dnc():
    vague = extract_details("Dopeher ke baad aana, maybe.", "C3", "V3")
    assert vague.language == "hinglish"
    assert vague.preferred_slot is None and vague.preferred_slot_confidence == "low"

    urgent = extract_details("There is a burning smell coming from the washing machine.", "C4", "V4")
    assert urgent.urgency == "urgent"
    assert "burning smell" in urgent.appliance_problem
    assert urgent.urgency_reason == "burning smell"

    dnc = extract_details("Do not call me again.", "C5", "V5")
    assert dnc.do_not_call is True

    cancel = extract_details("Actually, I will not be home.", "C6", "V6")
    assert cancel.wants_cancel is True

    hinglish_ok = extract_details("AC thanda nahi kar raha hai. Landmark: near the bus stop. Shaam ko 5 baje aa jao.", "C7", "V7")
    assert hinglish_ok.language == "hinglish"
    assert hinglish_ok.preferred_slot == "S4"


def test_training_jsonl_has_10_valid_examples():
    path = ROOT / "data" / "training_examples.jsonl"
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 10
    languages = set()
    for line in lines:
        row = json.loads(line)
        messages = row["messages"]
        assert [m["role"] for m in messages] == ["system", "user", "assistant"]
        payload = json.loads(messages[2]["content"])
        parsed = ExtractedDetails(**payload)  # validates schema
        languages.add(parsed.language)
        # every output contains the required structured fields
        for key in ("language", "appliance_problem", "address_landmark", "preferred_slot", "urgency", "do_not_call", "wants_cancel"):
            assert key in payload
    assert {"en", "hi", "hinglish"} <= languages
