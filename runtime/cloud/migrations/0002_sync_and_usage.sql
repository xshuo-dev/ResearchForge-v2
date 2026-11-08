-- migrate:up
CREATE TABLE task_offer (
    id              uuid PRIMARY KEY,
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    device_id       uuid NOT NULL REFERENCES device(id) ON DELETE CASCADE,
    created_by      uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    title           text NOT NULL,
    payload         jsonb NOT NULL,
    state           text NOT NULL CHECK (state IN ('offered', 'approved', 'rejected', 'expired', 'accepted')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    decided_at      timestamptz,
    decided_by      uuid,
    runner_seq      bigint NOT NULL DEFAULT 0
);
CREATE INDEX task_offer_device_idx ON task_offer (device_id, state);

CREATE TABLE event_envelope (
    id              bigserial PRIMARY KEY,
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    device_id       uuid NOT NULL REFERENCES device(id) ON DELETE CASCADE,
    seq             bigint NOT NULL,
    kind            text NOT NULL,
    payload         jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (device_id, seq)
);

CREATE TABLE sync_ack (
    device_id       uuid PRIMARY KEY REFERENCES device(id) ON DELETE CASCADE,
    acked_seq       bigint NOT NULL DEFAULT 0,
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sync_file (
    id              uuid PRIMARY KEY,
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    device_id       uuid NOT NULL REFERENCES device(id) ON DELETE CASCADE,
    path            text NOT NULL,
    object_key      text NOT NULL,
    bytes           bigint NOT NULL,
    content_type    text NOT NULL,
    sha256          text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    UNIQUE (workspace_id, path, sha256)
);

CREATE TABLE model_usage (
    id              bigserial PRIMARY KEY,
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    user_id         uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    model           text NOT NULL,
    request_id      text NOT NULL UNIQUE,
    prompt_tokens   integer NOT NULL,
    completion_tokens integer NOT NULL,
    cost_micro_usd  bigint,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE budget (
    workspace_id    uuid PRIMARY KEY REFERENCES workspace(id) ON DELETE CASCADE,
    monthly_micro_usd bigint NOT NULL,
    reserved_micro_usd bigint NOT NULL DEFAULT 0,
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE byok_key (
    user_id         uuid PRIMARY KEY REFERENCES app_user(id) ON DELETE CASCADE,
    provider        text NOT NULL,
    ciphertext      text NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now()
);

-- migrate:down
DROP TABLE IF EXISTS byok_key;
DROP TABLE IF EXISTS budget;
DROP TABLE IF EXISTS model_usage;
DROP TABLE IF EXISTS sync_file;
DROP TABLE IF EXISTS sync_ack;
DROP TABLE IF EXISTS event_envelope;
DROP TABLE IF EXISTS task_offer;
