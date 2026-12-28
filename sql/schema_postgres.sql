-- PostgreSQL schema for operational data.
-- Tables: customers, technicians, visits, waiting_list, call_responses, final_schedule, twilio_call_sessions.
-- The SQLAlchemy models in src/db_postgres.py are the source of truth; this DDL mirrors them.

CREATE TABLE IF NOT EXISTS customers (
    customer_id         VARCHAR(10) PRIMARY KEY,
    name                VARCHAR(120) NOT NULL,
    phone               VARCHAR(20) NOT NULL,
    address             VARCHAR(255) NOT NULL,
    preferred_language  VARCHAR(10) NOT NULL DEFAULT 'en',
    do_not_call         BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS technicians (
    technician_id  VARCHAR(10) PRIMARY KEY,
    name           VARCHAR(120) NOT NULL,
    phone          VARCHAR(20) NOT NULL,
    skills         VARCHAR(255) NOT NULL,
    active         BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id       VARCHAR(12) PRIMARY KEY,
    customer_id    VARCHAR(10) NOT NULL REFERENCES customers(customer_id),
    technician_id  VARCHAR(10) NOT NULL REFERENCES technicians(technician_id),
    visit_date     DATE NOT NULL,
    slot_id        VARCHAR(2) NOT NULL CHECK (slot_id IN ('S1', 'S2', 'S3', 'S4')),
    appliance      VARCHAR(120) NOT NULL,
    status         VARCHAR(32) NOT NULL DEFAULT 'booked',
    notes          TEXT,
    created_at     TIMESTAMP NOT NULL DEFAULT NOW(),
    -- A technician can only hold one visit per date + slot.
    CONSTRAINT uq_visit_technician_slot UNIQUE (technician_id, visit_date, slot_id)
);

CREATE TABLE IF NOT EXISTS waiting_list (
    waiting_id               VARCHAR(10) PRIMARY KEY,
    customer_id              VARCHAR(10) NOT NULL REFERENCES customers(customer_id),
    appliance                VARCHAR(120) NOT NULL,
    problem                  VARCHAR(255) NOT NULL,
    preferred_slot           VARCHAR(2) NOT NULL CHECK (preferred_slot IN ('S1', 'S2', 'S3', 'S4')),
    priority                 INTEGER NOT NULL DEFAULT 100,
    status                   VARCHAR(24) NOT NULL DEFAULT 'waiting',  -- waiting | scheduled | cancelled
    assigned_slot_id         VARCHAR(2),
    assigned_technician_id   VARCHAR(10),
    added_at                 TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_responses (
    response_id          SERIAL PRIMARY KEY,
    visit_id             VARCHAR(12) NOT NULL REFERENCES visits(visit_id),
    customer_id          VARCHAR(10) NOT NULL REFERENCES customers(customer_id),
    attempt_no           INTEGER NOT NULL,
    channel              VARCHAR(12) NOT NULL,  -- dtmf | text | speech | no_answer
    dtmf_key             VARCHAR(2),
    message_text         TEXT,
    response_status      VARCHAR(32) NOT NULL,  -- invalid_key | key_accepted | no_answer | free_text
    final_call_outcome   VARCHAR(32) NOT NULL,  -- confirmed | rescheduled | cancelled | no_answer | invalid_response | do_not_call | needs_human
    human_handoff        BOOLEAN NOT NULL DEFAULT FALSE,
    handoff_reason       TEXT,
    recorded_at          TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS final_schedule (
    schedule_id    SERIAL PRIMARY KEY,
    visit_id       VARCHAR(12) REFERENCES visits(visit_id),  -- NULL for waiting-list bookings
    customer_id    VARCHAR(10) NOT NULL REFERENCES customers(customer_id),
    technician_id  VARCHAR(10) NOT NULL REFERENCES technicians(technician_id),
    visit_date     DATE NOT NULL,
    slot_id        VARCHAR(2) NOT NULL CHECK (slot_id IN ('S1', 'S2', 'S3', 'S4')),
    status         VARCHAR(32) NOT NULL DEFAULT 'scheduled',  -- scheduled | escalated_human | scheduled_from_waitlist
    reason         TEXT NOT NULL,
    created_at     TIMESTAMP NOT NULL DEFAULT NOW(),
    -- Hard guarantee: the same technician + date + slot cannot be booked twice.
    CONSTRAINT uq_final_schedule_technician_slot UNIQUE (technician_id, visit_date, slot_id)
);

CREATE TABLE IF NOT EXISTS twilio_call_sessions (
    call_sid     VARCHAR(64) PRIMARY KEY,
    visit_id     VARCHAR(12) NOT NULL REFERENCES visits(visit_id),
    phase        VARCHAR(16) NOT NULL DEFAULT 'ivr',
    finalized    BOOLEAN NOT NULL DEFAULT FALSE,
    state_json   TEXT NOT NULL,
    created_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS outbound_call_attempts (
    attempt_id   SERIAL PRIMARY KEY,
    visit_id     VARCHAR(12) NOT NULL REFERENCES visits(visit_id),
    customer_id  VARCHAR(10) NOT NULL REFERENCES customers(customer_id),
    attempt_no   INTEGER NOT NULL,
    call_sid     VARCHAR(64),
    status       VARCHAR(24) NOT NULL DEFAULT 'initiated',
    created_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_outbound_attempt_visit_no UNIQUE (visit_id, attempt_no)
);

CREATE INDEX IF NOT EXISTS idx_visits_date ON visits (visit_date);
CREATE INDEX IF NOT EXISTS idx_outbound_attempt_call_sid ON outbound_call_attempts (call_sid);
CREATE INDEX IF NOT EXISTS idx_call_responses_visit ON call_responses (visit_id);
CREATE INDEX IF NOT EXISTS idx_final_schedule_date ON final_schedule (visit_date);
CREATE INDEX IF NOT EXISTS idx_waiting_list_status ON waiting_list (status, priority);
