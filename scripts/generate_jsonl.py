"""Generate data/training_examples.jsonl: 10 Hindi/English/Hinglish -> JSON examples.

Run: python scripts/generate_jsonl.py
(No model training is required; these are sample fine-tuning rows for the
Detail agent's structured extraction task.)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nlu import extract_details  # noqa: E402

SYSTEM_PROMPT = (
    "You extract structured visit details from a customer's reply on a home-appliance repair confirmation call. "
    "Replies may be English, Hindi or Hinglish free text/speech. Return only the JSON object with keys: "
    "customer_id, visit_id, language, appliance_problem, address_landmark, preferred_slot_text, preferred_slot "
    "(S1=09:00-11:00, S2=11:00-13:00, S3=14:00-16:00, S4=16:00-18:00), preferred_slot_confidence, urgency, "
    "urgency_reason, wants_human, do_not_call, wants_cancel, question, notes."
)

EXAMPLES = [
    ("E01", "C101", "V101", "en", "The washing machine is leaking water. Landmark is opposite Sai Temple. 11 AM works for me."),
    ("E02", "C102", "V102", "hi", "फ्रिज ठंडा नहीं कर रहा है। घर के पास वाली दुकान के सामने है। सुबह का समय ठीक है।"),
    ("E03", "C103", "V103", "hinglish", "AC thanda nahi kar raha hai. Landmark: near the bus stop. Shaam ko 5 baje aa jao."),
    ("E04", "C104", "V104", "en", "There is a burning smell coming from the microwave oven. Please help!"),
    ("E05", "C105", "V105", "hi", "मुझे दोबारा कॉल मत करना।"),
    ("E06", "C106", "V106", "en", "Actually, I will not be home tomorrow, please cancel my visit."),
    ("E07", "C107", "V107", "hinglish", "Dopeher ke baad aana, maybe."),
    ("E08", "C108", "V108", "en", "How much will the repair cost for my AC?"),
    ("E09", "C109", "V109", "en", "The AC is not cooling at all. Landmark is near the community gate. Preferably around 3 pm."),
    ("E10", "C110", "V110", "hi", "माइक्रोवेव गरम नहीं कर रहा है। दुकान के बगल में है। शाम का समय ठीक है।"),
]


def main() -> None:
    out_path = ROOT / "data" / "training_examples.jsonl"
    lines = []
    for example_id, customer_id, visit_id, _expected_lang, text in EXAMPLES:
        result = extract_details(text, customer_id, visit_id)
        payload = result.model_dump()
        payload.pop("notes", None)
        row = {
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text},
                {"role": "assistant", "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))},
            ]
        }
        lines.append(json.dumps(row, ensure_ascii=False))
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(lines)} examples to {out_path}")


if __name__ == "__main__":
    main()
