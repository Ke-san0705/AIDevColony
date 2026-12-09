BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS policies (
    policy_id TEXT PRIMARY KEY NOT NULL,
    policy_version INTEGER NOT NULL CHECK (policy_version >= 1),
    allowlist TEXT NOT NULL DEFAULT '[]',
    limits TEXT NOT NULL DEFAULT '{}',
    consumption TEXT NOT NULL DEFAULT '{}',
    approval_rules TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY NOT NULL,
    repo_ref TEXT NOT NULL,
    goal TEXT NOT NULL,
    policy_id TEXT REFERENCES policies (policy_id),
    default_branch TEXT NOT NULL,
    state TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    agent_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    capabilities TEXT NOT NULL DEFAULT '[]',
    active_roles TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    session_ref TEXT,
    PRIMARY KEY (project_id, agent_id)
);

CREATE TABLE IF NOT EXISTS tasks (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    task_id TEXT NOT NULL,
    dependencies TEXT NOT NULL DEFAULT '[]',
    assignee TEXT,
    state TEXT NOT NULL,
    criteria TEXT NOT NULL DEFAULT '[]',
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    lease TEXT,
    PRIMARY KEY (project_id, task_id),
    FOREIGN KEY (project_id, assignee) REFERENCES agents (project_id, agent_id)
);

CREATE TABLE IF NOT EXISTS discussions (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    discussion_id TEXT NOT NULL,
    participants TEXT NOT NULL DEFAULT '[]',
    proposals TEXT NOT NULL DEFAULT '[]',
    evidence TEXT NOT NULL DEFAULT '[]',
    decision TEXT,
    dissent TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (project_id, discussion_id)
);

CREATE TABLE IF NOT EXISTS runs (
    project_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    base_sha TEXT,
    head_sha TEXT,
    sandbox_ref TEXT,
    status TEXT NOT NULL,
    cost TEXT,
    PRIMARY KEY (project_id, run_id),
    FOREIGN KEY (project_id, task_id) REFERENCES tasks (project_id, task_id)
);

CREATE TABLE IF NOT EXISTS artifacts (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    artifact_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    provenance TEXT NOT NULL,
    test_report TEXT,
    review_status TEXT,
    review_sha TEXT,
    PRIMARY KEY (project_id, artifact_id)
);

CREATE TABLE IF NOT EXISTS memories (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    memory_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    summary TEXT NOT NULL,
    evidence_refs TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    confidence REAL,
    PRIMARY KEY (project_id, memory_id)
);

CREATE TABLE IF NOT EXISTS events (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    sequence INTEGER NOT NULL CHECK (sequence >= 1),
    event_id TEXT NOT NULL UNIQUE,
    schema_version INTEGER NOT NULL CHECK (schema_version = 1),
    timestamp TEXT NOT NULL,
    type TEXT NOT NULL,
    agent_id TEXT,
    task_id TEXT,
    run_id TEXT,
    correlation_id TEXT,
    source TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('demo', 'replay', 'live')),
    payload TEXT NOT NULL CHECK (json_valid(payload) AND json_type(payload) = 'object'),
    PRIMARY KEY (project_id, sequence)
);

-- Reject replacements even on connections with recursive triggers disabled.
CREATE TRIGGER IF NOT EXISTS events_no_replace
BEFORE INSERT ON events
WHEN EXISTS (SELECT 1 FROM events WHERE event_id = NEW.event_id)
  OR EXISTS (
    SELECT 1 FROM events WHERE project_id = NEW.project_id AND sequence = NEW.sequence
  )
BEGIN
    SELECT RAISE(ABORT, 'events are append-only');
END;

CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'events are append-only');
END;

CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'events are append-only');
END;

CREATE TABLE IF NOT EXISTS checkpoints (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    sequence INTEGER NOT NULL CHECK (sequence >= 0),
    state TEXT NOT NULL CHECK (json_valid(state) AND json_type(state) = 'object'),
    PRIMARY KEY (project_id, sequence)
);

-- The generation survives lease release and database reopen.
CREATE TABLE IF NOT EXISTS task_fences (
    project_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    generation INTEGER NOT NULL CHECK (generation > 0),
    PRIMARY KEY (project_id, task_id),
    FOREIGN KEY (project_id, task_id) REFERENCES tasks (project_id, task_id)
);

CREATE TABLE IF NOT EXISTS task_deduplication (
    project_id TEXT NOT NULL,
    dedupe_key TEXT NOT NULL,
    task_id TEXT NOT NULL,
    PRIMARY KEY (project_id, dedupe_key),
    FOREIGN KEY (project_id, task_id) REFERENCES tasks (project_id, task_id)
);

CREATE TABLE IF NOT EXISTS coordinator_operations (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    idempotency_key TEXT NOT NULL,
    request_digest TEXT NOT NULL,
    result TEXT NOT NULL CHECK (json_valid(result)),
    PRIMARY KEY (project_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS execution_ticks (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    tick_id TEXT NOT NULL,
    started_at REAL NOT NULL,
    PRIMARY KEY (project_id, tick_id)
);

CREATE TABLE IF NOT EXISTS execution_reservations (
    project_id TEXT NOT NULL,
    reservation_id TEXT NOT NULL,
    tick_id TEXT NOT NULL,
    utc_day TEXT NOT NULL,
    provider_calls INTEGER NOT NULL CHECK (provider_calls >= 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    PRIMARY KEY (project_id, reservation_id),
    FOREIGN KEY (project_id, tick_id) REFERENCES execution_ticks (project_id, tick_id)
);

CREATE INDEX IF NOT EXISTS execution_reservations_tick
ON execution_reservations (project_id, tick_id);
CREATE INDEX IF NOT EXISTS execution_reservations_day
ON execution_reservations (project_id, utc_day);
CREATE INDEX IF NOT EXISTS execution_reservations_active
ON execution_reservations (project_id) WHERE active = 1;

-- A committed claim precedes live effects. NULL means the outcome is uncertain.
CREATE TABLE IF NOT EXISTS discovery_deliveries (
    project_id TEXT NOT NULL REFERENCES projects (project_id),
    delivery_id TEXT NOT NULL,
    evidence_path TEXT NOT NULL,
    result TEXT CHECK (json_valid(result) AND json_type(result) = 'object'),
    PRIMARY KEY (project_id, delivery_id)
);

COMMIT;
