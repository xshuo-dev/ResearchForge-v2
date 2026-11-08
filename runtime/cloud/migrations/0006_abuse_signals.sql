-- Abuse signal ledger: every guarded action writes one row (P6-15).
-- A row is written even when the action is refused: the refusal is the evidence.
-- migrate:up
CREATE TABLE abuse_signal (
  id                uuid PRIMARY KEY,
  action            text NOT NULL,
  subject           text NOT NULL,
  outcome           text NOT NULL CHECK (outcome IN ('counted', 'blocked')),
  limit_per_window  integer NOT NULL,
  detail            jsonb,
  created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX abuse_signal_window ON abuse_signal (action, subject, created_at DESC);

-- migrate:down
DROP TABLE abuse_signal;
