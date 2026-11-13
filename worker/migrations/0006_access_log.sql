-- Internal panel: connection log (kept 90 days) and login throttling.
CREATE TABLE IF NOT EXISTS sentry_access_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT NOT NULL,
  ip TEXT,
  country TEXT,
  city TEXT,
  os TEXT,
  model TEXT,
  app_version TEXT,
  path TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_access_log_device ON sentry_access_log (device_id, id);
CREATE INDEX IF NOT EXISTS idx_access_log_created ON sentry_access_log (created_at);

CREATE TABLE IF NOT EXISTS sentry_panel_logins (
  ip TEXT PRIMARY KEY NOT NULL,
  fails INTEGER NOT NULL,
  window_start INTEGER NOT NULL
);
