-- RGPD consent evidence (also created lazily in code with CREATE IF NOT EXISTS).
CREATE TABLE IF NOT EXISTS sentry_consents (
  consent_id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL,
  action TEXT NOT NULL,
  accepted_at INTEGER NOT NULL,
  local_time TEXT,
  tz TEXT,
  ip TEXT,
  country TEXT,
  city TEXT,
  os TEXT,
  model TEXT,
  app_version TEXT,
  legal_version TEXT NOT NULL,
  language TEXT,
  legal_text TEXT NOT NULL,
  text_sha256 TEXT NOT NULL,
  record_sha256 TEXT NOT NULL,
  withdrawn_at INTEGER,
  disclaimer_version TEXT,
  disclaimer_text TEXT,
  disclaimer_sha256 TEXT
);
CREATE INDEX IF NOT EXISTS idx_consents_device ON sentry_consents (device_id);
CREATE INDEX IF NOT EXISTS idx_consents_time ON sentry_consents (accepted_at);
