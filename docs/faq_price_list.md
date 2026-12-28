# Home Appliance Repair — FAQ & price list (mock data)

> This is the human-readable copy of [data/faq_price_list.json](../data/faq_price_list.json), which is the actual RAG source used by `src/knowledge_base.py`.

## Prices
- **Visit / inspection fee:** Rs. 299 (adjusted against the repair bill if you proceed).
- **Standard service charges:** AC service Rs. 599 · refrigerator repair from Rs. 499 · washing machine repair from Rs. 499 · microwave oven repair from Rs. 399 · geyser repair from Rs. 449. Spare parts billed separately at actual cost.
- **Exact repair cost over the phone:** not confirmed by the agent — the technician confirms after diagnosis; a human follows up on quote requests. *(handoff to human)*

## FAQ
**Which appliances do you repair?** Air conditioners, refrigerators, washing machines, microwave ovens and geysers.

**Can I reschedule or cancel my visit?** Yes. Press 3 during the call to reschedule, press 2 to cancel, or simply tell the agent. Tomorrow's slots: 09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00 (subject to availability).

**How long does a repair visit take?** 60–90 minutes including diagnosis; each appointment sits inside a two-hour window.

**Do you bring spare parts?** Common parts are carried on the visit; rare parts need a follow-up visit arranged in advance.

**Is there a warranty?** 30-day labour warranty; spare parts carry the manufacturer's warranty (usually 3–12 months).

**Burning smell / smoke / sparks / gas leak / shock?** Stop using the appliance, switch off its power or gas line, keep everyone away. These are urgent and escalated to a human immediately. *(handoff to human)*

**Which areas do you serve?** Andheri, Bandra, Powai, Vikhroli, Thane and Navi Mumbai.

**How will I know when the technician is coming?** You get an SMS with the confirmed slot, technician name and contact number.

**What if the technician is late?** Support calls you if the technician is more than 20 minutes late; late-visit complaints go to a human. *(handoff to human)*

**What payment methods do you accept?** UPI, card or cash; digital invoice by SMS.

## Retrieval & handoff rule
- The retriever scores token overlap against the FAQ/price-list entries; the best entry must cover at least 60% of the question's content words.
- **Below threshold:** the agent replies "I don't have that in our FAQ or price list" and sends the customer to the human queue.
- **Entry flagged `needs_human`:** the agent gives the grounded answer and also sends the case to the human queue (e.g. exact repair cost, urgent safety issue, late technician).
- Mixed Hindi/English questions are handled in English by the offline retriever; an LLM key enables free-form grounded answering over the same retrieved context.
