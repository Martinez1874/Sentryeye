-- SentryAlert device identity registry. Existing tables are untouched.
CREATE TABLE IF NOT EXISTS sentry_devices (
  device_id TEXT PRIMARY KEY NOT NULL,
  token_hash TEXT NOT NULL UNIQUE,
  created_at INTEGER NOT NULL,
  revoked_at INTEGER
);
