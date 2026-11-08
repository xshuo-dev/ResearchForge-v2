-- migrate:up
CREATE TABLE app_user (
    id              uuid PRIMARY KEY,
    email           text NOT NULL,
    email_key       text NOT NULL UNIQUE,          -- lowercased email, used for lookup
    password_hash   text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    locked_until    timestamptz,
    reset_token     text,
    reset_expires   timestamptz
);

CREATE TABLE workspace (
    id              uuid PRIMARY KEY,
    name            text NOT NULL,
    kind            text NOT NULL CHECK (kind IN ('personal', 'organisation')),
    owner_id        uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE membership (
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    user_id         uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    role            text NOT NULL CHECK (role IN ('owner', 'admin', 'member')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workspace_id, user_id)
);

CREATE TABLE session (
    id              uuid PRIMARY KEY,
    user_id         uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    token_hash      text NOT NULL UNIQUE,
    csrf_token      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    revoked_at      timestamptz,
    user_agent      text,
    ip_hint         text
);

CREATE TABLE login_attempt (
    email_key       text NOT NULL,
    attempted_at    timestamptz NOT NULL DEFAULT now(),
    succeeded       boolean NOT NULL
);
CREATE INDEX login_attempt_email_idx ON login_attempt (email_key, attempted_at);

CREATE TABLE device (
    id              uuid PRIMARY KEY,
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    owner_id        uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    name            text NOT NULL,
    public_key      text NOT NULL,                 -- base64 Ed25519 public key
    fingerprint     text NOT NULL,
    state           text NOT NULL CHECK (state IN ('pending', 'approved', 'revoked')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    approved_at     timestamptz,
    revoked_at      timestamptz,
    UNIQUE (workspace_id, fingerprint)
);

CREATE TABLE pairing_code (
    code_hash       text PRIMARY KEY,
    user_id         uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    device_name     text NOT NULL,
    public_key      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    consumed_at     timestamptz,
    attempts        integer NOT NULL DEFAULT 0
);

-- migrate:down
DROP TABLE IF EXISTS pairing_code;
DROP TABLE IF EXISTS device;
DROP TABLE IF EXISTS login_attempt;
DROP TABLE IF EXISTS session;
DROP TABLE IF EXISTS membership;
DROP TABLE IF EXISTS workspace;
DROP TABLE IF EXISTS app_user;
