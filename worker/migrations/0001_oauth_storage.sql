-- SentryAlert OAuth storage. Separate tables; existing application tables are untouched.
CREATE TABLE IF NOT EXISTS sentry_oauth_states (
  state TEXT PRIMARY KEY NOT NULL,
  owner_id TEXT NOT NULL,
  expires_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sentry_oauth_states_expiry
  ON sentry_oauth_states(expires_at);

CREATE TABLE IF NOT EXISTS sentry_tesla_credentials (
  owner_id TEXT PRIMARY KEY NOT NULL,
  tokens_encrypted TEXT NOT NULL,
  access_expires_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
