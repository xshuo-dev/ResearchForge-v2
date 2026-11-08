-- migrate:up

-- Plans are data, not code: a price change is a row, never a release.
CREATE TABLE plan (
    id text PRIMARY KEY,
    name text NOT NULL,
    tier integer NOT NULL CHECK (tier >= 0),
    monthly_cents integer NOT NULL CHECK (monthly_cents >= 0),
    monthly_credits bigint NOT NULL CHECK (monthly_credits >= 0),
    max_concurrent_tasks integer NOT NULL CHECK (max_concurrent_tasks > 0),
    max_seats integer NOT NULL CHECK (max_seats > 0),
    gpu_allowed boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE subscription (
    workspace_id uuid PRIMARY KEY REFERENCES workspace(id) ON DELETE CASCADE,
    plan_id text NOT NULL REFERENCES plan(id),
    state text NOT NULL DEFAULT 'active'
        CHECK (state IN ('active', 'past_due', 'cancelled')),
    period_start timestamptz NOT NULL DEFAULT now(),
    period_end timestamptz NOT NULL,
    credits_granted bigint NOT NULL DEFAULT 0,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Append-only ledger. There is no UPDATE path: corrections are new rows.
CREATE TABLE credit_entry (
    id bigserial PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    delta bigint NOT NULL,
    reason text NOT NULL,
    idempotency_key text NOT NULL,
    request_id text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, idempotency_key)
);
CREATE INDEX credit_entry_workspace_idx ON credit_entry (workspace_id, created_at);

-- One row per model request: held -> settled | released. request_id is the guard
-- against double charging, including across retries.
CREATE TABLE usage_hold (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    request_id text NOT NULL UNIQUE,
    model text NOT NULL,
    held_micro_usd bigint NOT NULL CHECK (held_micro_usd >= 0),
    state text NOT NULL DEFAULT 'held'
        CHECK (state IN ('held', 'settled', 'released')),
    reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    closed_at timestamptz
);
CREATE INDEX usage_hold_workspace_idx ON usage_hold (workspace_id, state);

CREATE TABLE price (
    id text PRIMARY KEY,
    model text NOT NULL,
    currency text NOT NULL DEFAULT 'USD',
    prompt_micro_usd_per_mtok bigint,
    completion_micro_usd_per_mtok bigint,
    known boolean NOT NULL DEFAULT false,
    source text NOT NULL,
    effective_from timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX price_model_idx ON price (model, effective_from DESC);

CREATE TABLE plan_order (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    plan_id text NOT NULL REFERENCES plan(id),
    amount_cents integer NOT NULL CHECK (amount_cents >= 0),
    currency text NOT NULL DEFAULT 'USD',
    state text NOT NULL DEFAULT 'draft'
        CHECK (state IN ('draft', 'pending', 'paid', 'failed', 'refunded', 'cancelled')),
    provider text NOT NULL DEFAULT 'sandbox',
    provider_ref text,
    idempotency_key text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, idempotency_key)
);

CREATE TABLE order_event (
    id bigserial PRIMARY KEY,
    order_id uuid NOT NULL REFERENCES plan_order(id) ON DELETE CASCADE,
    kind text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    dedupe_key text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (order_id, dedupe_key)
);

-- migrate:down

DROP TABLE IF EXISTS order_event;
DROP TABLE IF EXISTS plan_order;
DROP TABLE IF EXISTS price;
DROP TABLE IF EXISTS usage_hold;
DROP TABLE IF EXISTS credit_entry;
DROP TABLE IF EXISTS subscription;
DROP TABLE IF EXISTS plan;
