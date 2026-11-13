-- Last known vehicle summary per owner (encrypted with the same AES-GCM key as the tokens).
-- Lets the API answer while the car sleeps and avoid live calls that would keep it awake.
CREATE TABLE IF NOT EXISTS sentry_vehicle_snapshots (
  owner_id TEXT PRIMARY KEY NOT NULL,
  data_encrypted TEXT NOT NULL,
  live_fetched_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
