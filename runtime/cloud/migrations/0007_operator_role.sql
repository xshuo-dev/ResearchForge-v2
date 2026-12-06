-- migrate:up
-- Operators are a database role, not an email allowlist: an email check can be
-- preempted by whoever registers the address first, a role can only be granted
-- by someone who already has one.
ALTER TABLE app_user ADD COLUMN is_operator boolean NOT NULL DEFAULT false;

-- S-03: login lockout is counted per address; recording the client hint per
-- attempt lets the auth layer also cap how many distinct addresses one client
-- can hurt in a window (targeted-lockout DoS mitigation).
ALTER TABLE login_attempt ADD COLUMN client_hint text NOT NULL DEFAULT '';
CREATE INDEX login_attempt_client_idx ON login_attempt (client_hint, attempted_at);

-- migrate:down
DROP INDEX IF EXISTS login_attempt_client_idx;
ALTER TABLE login_attempt DROP COLUMN client_hint;
ALTER TABLE app_user DROP COLUMN is_operator;
