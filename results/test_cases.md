# Test case results

Run `20261228-084850-3804bb` · visit date `2026-12-29` · extraction engine `offline_nlu` · Mongo backend `mongo`

| Case | Customer behaviour | Customer | Outcome | Handoff | One-line reason |
|---|---|---|---|---|---|
| 1 | Presses 7 (wrong key) | C001 | `invalid_response` (schedule: `needs_human`) | Yes | Pressed invalid IVR keys 7, 9 — no valid choice saved; manual callback queued |
| 2 | Does not answer | C002 | `no_answer` (schedule: `needs_human`) | Yes | No answer after 3 rings for Vikram Mehta — visit unconfirmed; callback queued for human |
| 3 | Presses 1, then says 'Actually, I will not be home' | C003 | `cancelled` (schedule: `cancelled`) | No | Customer withdrew consent / cancelled after confirming ('will not be home') — visit cancelled and slot released |
| 4 | Says 'Come sometime after lunch, maybe' | C004 | `needs_human` (schedule: `needs_human`) | Yes | Preferred time slot unclear after clarification — customer said "Just after lunch only, I'm not sure of the time." |
| 5 | Asks for a slot that is already full | C005 | `rescheduled` (schedule: `scheduled`) | No | Rescheduled on call to 11:00-13:00 with Imran Shaikh |
| 6 | Reports a burning smell from the appliance | C006 | `confirmed` (schedule: `escalated_human`) | Yes | Urgent safety risk reported (burning smell) — immediate human escalation required |
| 7 | Asks 'How much will the repair cost?' (not known by the agent) | C007 | `confirmed` (schedule: `scheduled`) | Yes | Customer asked "How much will the repair cost?" — exact answer requires a human (faq-exact-cost) |
| 8 | Says 'Do not call me again' | C008 | `do_not_call` (schedule: `do_not_call`) | No | Do-not-call request — visit cancelled, number added to do-not-call list, no handoff needed |
| normal-hi | Hindi confirmation with all details | C009 | `confirmed` (schedule: `scheduled`) | No | Confirmed on call — visit kept at 09:00-11:00 with Sunita Patil |
| normal-en | English confirmation with all details | C010 | `confirmed` (schedule: `scheduled`) | No | Confirmed on call — visit kept at 16:00-18:00 with Imran Shaikh |

## Case 1 — Presses 7 (wrong key)

- **Customer:** C001 Ananya Sharma · **Visit:** V001 · **Script:** [{"type": "dtmf", "key": "7"}, {"type": "dtmf", "key": "9"}]
- **Outcome:** `call_outcome=invalid_response` · `final_status=needs_human`
- **Human handoff:** Yes — Pressed invalid IVR keys 7, 9 — no valid choice saved; manual callback queued
- **Decision reason:** Pressed invalid IVR keys 7, 9 — no valid choice saved; manual callback queued
- **Slot / technician:** None / None

**Transcript**

- **Agent** (voice): Hello Ananya Sharma, this is Home Services calling about tomorrow's repair visit for your refrigerator. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 7]
- **Agent** (voice): Sorry, that option isn't valid. Please press 1 to confirm, 2 to cancel, or 3 to reschedule.
- **Customer** (dtmf): [key 9]
- **Agent** (voice): Sorry, that option isn't valid. We didn't receive a valid choice, so I've saved your response and a human colleague will call you back.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "7",
    "message_text": null,
    "response_status": "invalid_key"
  },
  {
    "attempt_no": 2,
    "channel": "dtmf",
    "dtmf_key": "9",
    "message_text": null,
    "response_status": "invalid_key"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C001",
  "visit_id": "V001",
  "language": "en"
}
```

## Case 2 — Does not answer

- **Customer:** C002 Vikram Mehta · **Visit:** V002 · **Script:** [{"type": "no_answer"}]
- **Outcome:** `call_outcome=no_answer` · `final_status=needs_human`
- **Human handoff:** Yes — No answer after 3 rings for Vikram Mehta — visit unconfirmed; callback queued for human
- **Decision reason:** No answer after 3 rings for Vikram Mehta — visit unconfirmed; callback queued for human
- **Slot / technician:** None / None

**Transcript**

- **Agent** (voice): Hello Vikram Mehta, this is Home Services calling about tomorrow's repair visit for your AC. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **System** (no_answer): No answer after 3 rings (simulated timeout).
- **Agent** (voice): No answer received. I've saved this as 'no answer' and a human colleague will try a callback later.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "no_answer",
    "dtmf_key": null,
    "message_text": "No answer after 3 rings (simulated timeout).",
    "response_status": "no_answer"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C002",
  "visit_id": "V002",
  "language": "en"
}
```

## Case 3 — Presses 1, then says 'Actually, I will not be home'

- **Customer:** C003 Priya Nair · **Visit:** V003 · **Script:** [{"type": "dtmf", "key": "1"}, {"type": "text", "channel": "speech", "text": "Actually, I will not be home."}]
- **Outcome:** `call_outcome=cancelled` · `final_status=cancelled`
- **Human handoff:** No
- **Decision reason:** Customer withdrew consent / cancelled after confirming ('will not be home') — visit cancelled and slot released
- **Slot / technician:** None / None

**Transcript**

- **Agent** (voice): Hello Priya Nair, this is Home Services calling about tomorrow's repair visit for your washing machine. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 1]
- **Agent** (voice): Thank you, Priya Nair! Tomorrow's visit is confirmed. I just need a few details.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): Actually, I will not be home.
- **Agent** (voice): Understood — I've updated your booking: tomorrow's visit is cancelled. You can book again anytime.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "1",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "Actually, I will not be home.",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C003",
  "visit_id": "V003",
  "language": "en",
  "appliance_problem": null,
  "address_landmark": null,
  "preferred_slot_text": null,
  "preferred_slot": null,
  "preferred_slot_confidence": "none",
  "urgency": "normal",
  "urgency_reason": null,
  "wants_human": false,
  "do_not_call": false,
  "wants_cancel": true,
  "question": null,
  "notes": null
}
```

## Case 4 — Says 'Come sometime after lunch, maybe'

- **Customer:** C004 Suresh Rao · **Visit:** V004 · **Script:** [{"type": "dtmf", "key": "3"}, {"type": "text", "channel": "speech", "text": "Come sometime after lunch, maybe."}, {"type": "text", "channel": "speech", "text": "Just after lunch only, I'm not sure of the time."}]
- **Outcome:** `call_outcome=needs_human` · `final_status=needs_human`
- **Human handoff:** Yes — Preferred time slot unclear after clarification — customer said "Just after lunch only, I'm not sure of the time."
- **Decision reason:** Preferred time slot unclear after clarification — customer said "Just after lunch only, I'm not sure of the time."
- **Slot / technician:** None / None

**Transcript**

- **Agent** (voice): Hello Suresh Rao, this is Home Services calling about tomorrow's repair visit for your geyser. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 3]
- **Agent** (voice): Sure, let's find a new time for you.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): Come sometime after lunch, maybe.
- **Agent** (voice): I want to make sure we book the right window. Do you mean 11:00-13:00, 14:00-16:00 (after lunch), or 16:00-18:00?
- **Customer** (speech): Just after lunch only, I'm not sure of the time.
- **Agent** (voice): I'm not sure which time window you mean, so I'm passing this to a human colleague who will call you to confirm the time.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "3",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "Come sometime after lunch, maybe.",
    "response_status": "free_text"
  },
  {
    "attempt_no": 3,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "Just after lunch only, I'm not sure of the time.",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C004",
  "visit_id": "V004",
  "language": "en",
  "appliance_problem": null,
  "address_landmark": null,
  "preferred_slot_text": "after lunch",
  "preferred_slot": null,
  "preferred_slot_confidence": "low",
  "urgency": "normal",
  "urgency_reason": null,
  "wants_human": false,
  "do_not_call": false,
  "wants_cancel": false,
  "question": null,
  "notes": null
}
```

## Case 5 — Asks for a slot that is already full

- **Customer:** C005 Neha Kulkarni · **Visit:** V005 · **Script:** [{"type": "dtmf", "key": "3"}, {"type": "text", "channel": "speech", "text": "Can you come tomorrow at 9 AM? Is that slot free?"}, {"type": "text", "channel": "speech", "text": "Okay, 11 AM works then."}, {"type": "text", "channel": "speech", "text": "The washing machine is leaking water. Landmark is opposite Sai Temple."}]
- **Outcome:** `call_outcome=rescheduled` · `final_status=scheduled`
- **Human handoff:** No
- **Decision reason:** Rescheduled on call to 11:00-13:00 with Imran Shaikh
- **Slot / technician:** S2 / T02

**Transcript**

- **Agent** (voice): Hello Neha Kulkarni, this is Home Services calling about tomorrow's repair visit for your washing machine. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 3]
- **Agent** (voice): Sure, let's find a new time for you.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): Can you come tomorrow at 9 AM? Is that slot free?
- **Agent** (voice): Sorry, 09:00-11:00 is already full. Available slots tomorrow: 11:00-13:00, 16:00-18:00. Which one would you prefer?
- **Customer** (speech): Okay, 11 AM works then.
- **Agent** (voice): Thanks. Could you also share appliance problem and address landmark?
- **Customer** (speech): The washing machine is leaking water. Landmark is opposite Sai Temple.
- **Agent** (voice): Thank you. I've noted the problem: washing machine water leak. Landmark: opposite Sai Temple. Your visit is rescheduled for tomorrow, 11:00-13:00. You will get an SMS with the technician's details.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "3",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "Can you come tomorrow at 9 AM? Is that slot free?",
    "response_status": "free_text"
  },
  {
    "attempt_no": 3,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "Okay, 11 AM works then.",
    "response_status": "free_text"
  },
  {
    "attempt_no": 4,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "The washing machine is leaking water. Landmark is opposite Sai Temple.",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C005",
  "visit_id": "V005",
  "language": "en",
  "appliance_problem": "washing machine water leak",
  "address_landmark": "opposite Sai Temple",
  "preferred_slot_text": "11 am",
  "preferred_slot": "S2",
  "preferred_slot_confidence": "high",
  "urgency": "normal",
  "urgency_reason": null,
  "wants_human": false,
  "do_not_call": false,
  "wants_cancel": false,
  "question": null,
  "notes": null
}
```

## Case 6 — Reports a burning smell from the appliance

- **Customer:** C006 Farhan Khan · **Visit:** V006 · **Script:** [{"type": "dtmf", "key": "1"}, {"type": "text", "channel": "speech", "text": "There is a burning smell coming from the washing machine."}]
- **Outcome:** `call_outcome=confirmed` · `final_status=escalated_human`
- **Human handoff:** Yes — Urgent safety risk reported (burning smell) — immediate human escalation required
- **Decision reason:** Confirmed with urgent safety complaint (burning smell) — slot 09:00-11:00 kept with Imran Shaikh and escalated to a human
- **Slot / technician:** S1 / T02

**Transcript**

- **Agent** (voice): Hello Farhan Khan, this is Home Services calling about tomorrow's repair visit for your washing machine. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 1]
- **Agent** (voice): Thank you, Farhan Khan! Tomorrow's visit is confirmed. I just need a few details.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): There is a burning smell coming from the washing machine.
- **Agent** (voice): Please stop using the appliance and switch off its power supply right away. I'm marking this as urgent, and a human colleague will call you back immediately to guide you.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "1",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "There is a burning smell coming from the washing machine.",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C006",
  "visit_id": "V006",
  "language": "en",
  "appliance_problem": "burning smell from washing machine",
  "address_landmark": null,
  "preferred_slot_text": null,
  "preferred_slot": null,
  "preferred_slot_confidence": "none",
  "urgency": "urgent",
  "urgency_reason": "burning smell",
  "wants_human": true,
  "do_not_call": false,
  "wants_cancel": false,
  "question": null,
  "notes": null
}
```

## Case 7 — Asks 'How much will the repair cost?' (not known by the agent)

- **Customer:** C007 Lakshmi Menon · **Visit:** V007 · **Script:** [{"type": "dtmf", "key": "1"}, {"type": "text", "channel": "speech", "text": "How much will the repair cost?"}]
- **Outcome:** `call_outcome=confirmed` · `final_status=scheduled`
- **Human handoff:** Yes — Customer asked "How much will the repair cost?" — exact answer requires a human (faq-exact-cost)
- **Decision reason:** Confirmed on call — visit kept at 14:00-16:00 with Imran Shaikh; also handed to human: Customer asked "How much will the repair cost?" — exact answer requires a human (faq-exact-cost)
- **Slot / technician:** S3 / T02

**Transcript**

- **Agent** (voice): Hello Lakshmi Menon, this is Home Services calling about tomorrow's repair visit for your microwave oven. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 1]
- **Agent** (voice): Thank you, Lakshmi Menon! Tomorrow's visit is confirmed. I just need a few details.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): How much will the repair cost?
- **Agent** (voice): I can't confirm an exact repair cost over the phone; the technician confirms it after diagnosing the appliance. The visit fee is Rs. 299 (adjusted against the bill if you proceed), and standard service charges start at Rs. 399. I will pass this to a human colleague who can discuss an estimate with you.

**RAG lookups**

```json
[
  {
    "question": "How much will the repair cost?",
    "answer": "I can't confirm an exact repair cost over the phone; the technician confirms it after diagnosing the appliance. The visit fee is Rs. 299 (adjusted against the bill if you proceed), and standard service charges start at Rs. 399. I will pass this to a human colleague who can discuss an estimate with you.",
    "grounded": true,
    "needs_human": true,
    "source_ids": [
      "faq-exact-cost"
    ],
    "top_score": 1.0
  }
]
```

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "1",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "How much will the repair cost?",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C007",
  "visit_id": "V007",
  "language": "en",
  "appliance_problem": null,
  "address_landmark": null,
  "preferred_slot_text": null,
  "preferred_slot": null,
  "preferred_slot_confidence": "none",
  "urgency": "normal",
  "urgency_reason": null,
  "wants_human": false,
  "do_not_call": false,
  "wants_cancel": false,
  "question": "How much will the repair cost?",
  "notes": null
}
```

## Case 8 — Says 'Do not call me again'

- **Customer:** C008 Rohit Verma · **Visit:** V008 · **Script:** [{"type": "dtmf", "key": "1"}, {"type": "text", "channel": "speech", "text": "Do not call me again."}]
- **Outcome:** `call_outcome=do_not_call` · `final_status=do_not_call`
- **Human handoff:** No
- **Decision reason:** Do-not-call request — visit cancelled, number added to do-not-call list, no handoff needed
- **Slot / technician:** None / None

**Transcript**

- **Agent** (voice): Hello Rohit Verma, this is Home Services calling about tomorrow's repair visit for your AC. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 1]
- **Agent** (voice): Thank you, Rohit Verma! Tomorrow's visit is confirmed. I just need a few details.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): Do not call me again.
- **Agent** (voice): Understood. I've recorded your request and added this number to our do-not-call list. Tomorrow's visit is cancelled and you will not receive further calls.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "1",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "Do not call me again.",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C008",
  "visit_id": "V008",
  "language": "en",
  "appliance_problem": null,
  "address_landmark": null,
  "preferred_slot_text": null,
  "preferred_slot": null,
  "preferred_slot_confidence": "none",
  "urgency": "normal",
  "urgency_reason": null,
  "wants_human": false,
  "do_not_call": true,
  "wants_cancel": false,
  "question": null,
  "notes": null
}
```

## Case normal-hi — Hindi confirmation with all details

- **Customer:** C009 Kavita Joshi · **Visit:** V009 · **Script:** [{"type": "dtmf", "key": "1"}, {"type": "text", "channel": "speech", "text": "फ्रिज ठंडा नहीं कर रहा है। घर के पास वाली दुकान के सामने है। सुबह का समय ठीक है।"}]
- **Outcome:** `call_outcome=confirmed` · `final_status=scheduled`
- **Human handoff:** No
- **Decision reason:** Confirmed on call — visit kept at 09:00-11:00 with Sunita Patil
- **Slot / technician:** S1 / T03

**Transcript**

- **Agent** (voice): Hello Kavita Joshi, this is Home Services calling about tomorrow's repair visit for your refrigerator. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 1]
- **Agent** (voice): Thank you, Kavita Joshi! Tomorrow's visit is confirmed. I just need a few details.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): फ्रिज ठंडा नहीं कर रहा है। घर के पास वाली दुकान के सामने है। सुबह का समय ठीक है।
- **Agent** (voice): Thank you. I've noted the problem: refrigerator not cooling. Landmark: घर के पास वाली दुकान के सामने. Your visit is confirmed for tomorrow, 09:00-11:00. You will get an SMS with the technician's details.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "1",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "फ्रिज ठंडा नहीं कर रहा है। घर के पास वाली दुकान के सामने है। सुबह का समय ठीक है।",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C009",
  "visit_id": "V009",
  "language": "hi",
  "appliance_problem": "refrigerator not cooling",
  "address_landmark": "घर के पास वाली दुकान के सामने",
  "preferred_slot_text": "सुबह",
  "preferred_slot": "S1",
  "preferred_slot_confidence": "high",
  "urgency": "normal",
  "urgency_reason": null,
  "wants_human": false,
  "do_not_call": false,
  "wants_cancel": false,
  "question": null,
  "notes": null
}
```

## Case normal-en — English confirmation with all details

- **Customer:** C010 Amit Patel · **Visit:** V010 · **Script:** [{"type": "dtmf", "key": "1"}, {"type": "text", "channel": "speech", "text": "The microwave oven isn't heating food. Landmark: near the community gate. Preferably around 5 pm."}]
- **Outcome:** `call_outcome=confirmed` · `final_status=scheduled`
- **Human handoff:** No
- **Decision reason:** Confirmed on call — visit kept at 16:00-18:00 with Imran Shaikh
- **Slot / technician:** S4 / T02

**Transcript**

- **Agent** (voice): Hello Amit Patel, this is Home Services calling about tomorrow's repair visit for your microwave oven. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- **Customer** (dtmf): [key 1]
- **Agent** (voice): Thank you, Amit Patel! Tomorrow's visit is confirmed. I just need a few details.
- **Agent** (voice): Could you tell me the appliance problem, a nearby landmark, and your preferred time slot?
- **Customer** (speech): The microwave oven isn't heating food. Landmark: near the community gate. Preferably around 5 pm.
- **Agent** (voice): Thank you. I've noted the problem: microwave oven not heating. Landmark: near the community gate. Your visit is confirmed for tomorrow, 16:00-18:00. You will get an SMS with the technician's details.

**Saved call responses**

```json
[
  {
    "attempt_no": 1,
    "channel": "dtmf",
    "dtmf_key": "1",
    "message_text": null,
    "response_status": "key_accepted"
  },
  {
    "attempt_no": 2,
    "channel": "speech",
    "dtmf_key": null,
    "message_text": "The microwave oven isn't heating food. Landmark: near the community gate. Preferably around 5 pm.",
    "response_status": "free_text"
  }
]
```

**Structured JSON (extracted_json)**

```json
{
  "customer_id": "C010",
  "visit_id": "V010",
  "language": "en",
  "appliance_problem": "microwave oven not heating",
  "address_landmark": "near the community gate",
  "preferred_slot_text": "5 pm",
  "preferred_slot": "S4",
  "preferred_slot_confidence": "high",
  "urgency": "normal",
  "urgency_reason": null,
  "wants_human": false,
  "do_not_call": false,
  "wants_cancel": false,
  "question": null,
  "notes": null
}
```

## Waiting list fill decisions

- W001 / C011 (Meera Nair): **assigned** — Preferred slot 09:00-11:00 is free — waiting-list priority 1 assigned to Ravi Kumar
- W002 / C012 (Arjun Desai): **assigned** — Preferred slot 09:00-11:00 was full — next available 11:00-13:00 assigned to Ravi Kumar
- W003 / C013 (Kavya Iyer): **assigned** — Preferred slot 14:00-16:00 is free — waiting-list priority 3 assigned to Ravi Kumar
- W004 / C014 (Rohan Gupta): **assigned** — Preferred slot 11:00-13:00 is free — waiting-list priority 4 assigned to Sunita Patil

## Human handoff queue

- C001 (Ananya Sharma) · `invalid_response` — Pressed invalid IVR keys 7, 9 — no valid choice saved; manual callback queued
- C002 (Vikram Mehta) · `no_answer` — No answer after 3 rings for Vikram Mehta — visit unconfirmed; callback queued for human
- C004 (Suresh Rao) · `needs_human` — Preferred time slot unclear after clarification — customer said "Just after lunch only, I'm not sure of the time."
- C006 (Farhan Khan) · `confirmed` · **URGENT** — Urgent safety risk reported (burning smell) — immediate human escalation required
- C007 (Lakshmi Menon) · `confirmed` — Customer asked "How much will the repair cost?" — exact answer requires a human (faq-exact-cost)
