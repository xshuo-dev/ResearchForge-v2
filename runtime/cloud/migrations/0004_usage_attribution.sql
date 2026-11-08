-- migrate:up

-- Usage is attributed to a workspace, but not always to a browser session: a task
-- started from the desktop device settles model usage with no logged-in user. Making
-- the column nullable records that honestly instead of inventing a user id.
ALTER TABLE model_usage ALTER COLUMN user_id DROP NOT NULL;

-- migrate:down

DELETE FROM model_usage WHERE user_id IS NULL;
ALTER TABLE model_usage ALTER COLUMN user_id SET NOT NULL;
