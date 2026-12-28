"""Simulated customer behaviour for the 10 booked visits (text/DTMF simulation).

Calls are executed in the order listed here (C005 runs first so that the
"9 AM is already full" test case sees the seeded full slot before other
customers release slots).
"""
from __future__ import annotations

from typing import Any

SIMULATED_CALLS: list[dict[str, Any]] = [
    {
        "test_case": "5",
        "title": "Asks for a slot that is already full",
        "customer_id": "C005",
        "visit_id": "V005",
        "script": [
            {"type": "dtmf", "key": "3"},
            {"type": "text", "channel": "speech", "text": "Can you come tomorrow at 9 AM? Is that slot free?"},
            {"type": "text", "channel": "speech", "text": "Okay, 11 AM works then."},
            {"type": "text", "channel": "speech", "text": "The washing machine is leaking water. Landmark is opposite Sai Temple."},
        ],
    },
    {
        "test_case": "1",
        "title": "Presses 7 (wrong key)",
        "customer_id": "C001",
        "visit_id": "V001",
        "script": [
            {"type": "dtmf", "key": "7"},
            {"type": "dtmf", "key": "9"},
        ],
    },
    {
        "test_case": "2",
        "title": "Does not answer",
        "customer_id": "C002",
        "visit_id": "V002",
        "script": [{"type": "no_answer"}],
    },
    {
        "test_case": "3",
        "title": "Presses 1, then says 'Actually, I will not be home'",
        "customer_id": "C003",
        "visit_id": "V003",
        "script": [
            {"type": "dtmf", "key": "1"},
            {"type": "text", "channel": "speech", "text": "Actually, I will not be home."},
        ],
    },
    {
        "test_case": "4",
        "title": "Says 'Come sometime after lunch, maybe'",
        "customer_id": "C004",
        "visit_id": "V004",
        "script": [
            {"type": "dtmf", "key": "3"},
            {"type": "text", "channel": "speech", "text": "Come sometime after lunch, maybe."},
            {"type": "text", "channel": "speech", "text": "Just after lunch only, I'm not sure of the time."},
        ],
    },
    {
        "test_case": "6",
        "title": "Reports a burning smell from the appliance",
        "customer_id": "C006",
        "visit_id": "V006",
        "script": [
            {"type": "dtmf", "key": "1"},
            {"type": "text", "channel": "speech", "text": "There is a burning smell coming from the washing machine."},
        ],
    },
    {
        "test_case": "7",
        "title": "Asks 'How much will the repair cost?' (not known by the agent)",
        "customer_id": "C007",
        "visit_id": "V007",
        "script": [
            {"type": "dtmf", "key": "1"},
            {"type": "text", "channel": "speech", "text": "How much will the repair cost?"},
        ],
    },
    {
        "test_case": "8",
        "title": "Says 'Do not call me again'",
        "customer_id": "C008",
        "visit_id": "V008",
        "script": [
            {"type": "dtmf", "key": "1"},
            {"type": "text", "channel": "speech", "text": "Do not call me again."},
        ],
    },
    {
        "test_case": "normal-hi",
        "title": "Hindi confirmation with all details",
        "customer_id": "C009",
        "visit_id": "V009",
        "script": [
            {"type": "dtmf", "key": "1"},
            {
                "type": "text",
                "channel": "speech",
                "text": "फ्रिज ठंडा नहीं कर रहा है। घर के पास वाली दुकान के सामने है। सुबह का समय ठीक है।",
            },
        ],
    },
    {
        "test_case": "normal-en",
        "title": "English confirmation with all details",
        "customer_id": "C010",
        "visit_id": "V010",
        "script": [
            {"type": "dtmf", "key": "1"},
            {
                "type": "text",
                "channel": "speech",
                "text": "The microwave oven isn't heating food. Landmark: near the community gate. Preferably around 5 pm.",
            },
        ],
    },
]
