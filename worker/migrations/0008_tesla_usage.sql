-- Billable Fleet API requests per device and day (for the internal panel).
CREATE TABLE IF NOT EXISTS sentry_tesla_usage (device_id TEXT NOT NULL, day TEXT NOT NULL, calls INTEGER NOT NULL, PRIMARY KEY (device_id, day));
