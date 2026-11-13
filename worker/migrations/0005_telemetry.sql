-- Real-time alerts through Fleet Telemetry + Firebase Cloud Messaging.
CREATE TABLE IF NOT EXISTS sentry_device_vins (
  device_id TEXT PRIMARY KEY NOT NULL,
  vin TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sentry_device_vins_vin ON sentry_device_vins (vin);

CREATE TABLE IF NOT EXISTS sentry_push_tokens (
  device_id TEXT PRIMARY KEY NOT NULL,
  fcm_token TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);

-- Streaming configuration status per vehicle: configured | error.
CREATE TABLE IF NOT EXISTS sentry_telemetry_vehicles (
  vin TEXT PRIMARY KEY NOT NULL,
  status TEXT NOT NULL,
  detail TEXT,
  updated_at INTEGER NOT NULL
);

-- Last streamed values per vehicle (locked, sentry, battery, temperatures, tyres, online).
CREATE TABLE IF NOT EXISTS sentry_live_state (
  vin TEXT PRIMARY KEY NOT NULL,
  data TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
