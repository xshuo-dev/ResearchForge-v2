-- migrate:up

-- Publishers are the identity behind a package. A publisher key signs manifests, so
-- "the same author published this update" is a cryptographic claim, not a row in a table.
CREATE TABLE publisher (
    id uuid PRIMARY KEY,
    slug text NOT NULL UNIQUE,
    name text NOT NULL,
    contact text NOT NULL,
    state text NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'verified', 'suspended')),
    public_key text,
    fingerprint text,
    created_at timestamptz NOT NULL DEFAULT now(),
    verified_at timestamptz
);

CREATE TABLE market_package (
    id uuid PRIMARY KEY,
    publisher_id uuid NOT NULL REFERENCES publisher(id) ON DELETE CASCADE,
    extension_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('skill', 'mcp', 'plugin')),
    name text NOT NULL,
    summary text NOT NULL DEFAULT '',
    licence text NOT NULL DEFAULT 'unknown',
    state text NOT NULL DEFAULT 'draft'
        CHECK (state IN ('draft', 'in_review', 'approved', 'rejected', 'suspended')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (publisher_id, extension_id)
);

CREATE TABLE package_version (
    id uuid PRIMARY KEY,
    package_id uuid NOT NULL REFERENCES market_package(id) ON DELETE CASCADE,
    version text NOT NULL,
    digest_sha256 text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    permissions jsonb NOT NULL DEFAULT '[]'::jsonb,
    manifest jsonb NOT NULL DEFAULT '{}'::jsonb,
    state text NOT NULL DEFAULT 'in_review'
        CHECK (state IN ('in_review', 'approved', 'rejected', 'superseded')),
    submitted_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz,
    decided_by uuid,
    notes text,
    UNIQUE (package_id, version)
);

CREATE TABLE review_finding (
    id bigserial PRIMARY KEY,
    version_id uuid NOT NULL REFERENCES package_version(id) ON DELETE CASCADE,
    code text NOT NULL,
    severity text NOT NULL CHECK (severity IN ('info', 'warn', 'blocker')),
    message text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE abuse_report (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    package_id uuid REFERENCES market_package(id) ON DELETE SET NULL,
    reason text NOT NULL,
    detail text NOT NULL DEFAULT '',
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'reviewed', 'dismissed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    triaged_at timestamptz
);

-- Privacy requests are recorded before they are executed so a deletion is auditable
-- even after the data is gone.
CREATE TABLE privacy_request (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL,
    workspace_id uuid,
    kind text NOT NULL CHECK (kind IN ('export', 'delete')),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'completed', 'failed')),
    artifact_path text,
    requested_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    note text
);

CREATE INDEX package_version_state_idx ON package_version (state, submitted_at);
CREATE INDEX abuse_report_state_idx ON abuse_report (state, created_at);

-- migrate:down

DROP TABLE IF EXISTS privacy_request;
DROP TABLE IF EXISTS abuse_report;
DROP TABLE IF EXISTS review_finding;
DROP TABLE IF EXISTS package_version;
DROP TABLE IF EXISTS market_package;
DROP TABLE IF EXISTS publisher;
