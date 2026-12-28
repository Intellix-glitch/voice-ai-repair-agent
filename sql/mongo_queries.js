// MongoDB (mongosh) equivalents of the queries used by the app (database: voice_agent)
//
// Collections:
//   call_transcripts     - one document per customer call: transcript, extracted_json, RAG lookups
//   agent_decision_logs  - one document per agent decision: schedule_assignment, call_outcome,
//                          human_handoff, waiting_list_fill

// 1. One saved document (a call that was handed to a human)
db.call_transcripts.findOne({ test_case: "4" });

// 2. Find all cases sent to a human in the latest run (this is MongoStore.human_handoff_cases)
db.agent_decision_logs
  .find(
    { run_id: "<RUN_ID>", human_handoff: true },
    { _id: 0, customer_id: 1, visit_id: 1, decision_type: 1, decision: 1, reason: 1, handoff_reason: 1, slot_id: 1, technician_id: 1 }
  )
  .sort({ customer_id: 1 });

// 3. Useful extras
// Decision trail for one customer
db.agent_decision_logs.find({ run_id: "<RUN_ID>", customer_id: "C005" }, { _id: 0 }).sort({ created_at: 1 });
// Waiting-list fills
db.agent_decision_logs.find({ run_id: "<RUN_ID>", decision_type: "waiting_list_fill" }, { _id: 0 });
// Transcripts with a RAG interaction
db.call_transcripts.find({ run_id: "<RUN_ID>", "rag_interactions.0": { $exists: true } }, { _id: 0, customer_id: 1, rag_interactions: 1 });
