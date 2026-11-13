-- Per-device outbox of alerts, so missed notifications are re-delivered in order
-- when the phone reconnects (also created lazily in code with CREATE IF NOT EXISTS).
CREATE TABLE IF NOT EXISTS sentry_pending_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT NOT NULL,
  event_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  title TEXT,
  description TEXT,
  occurred_at INTEGER NOT NULL,
  UNIQUE(device_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_pending_device ON sentry_pending_events (device_id, occurred_at);
