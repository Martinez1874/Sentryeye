-- Daily Fleet Telemetry compatibility check per vehicle (POST /api/1/vehicles/fleet_status).
CREATE TABLE IF NOT EXISTS sentry_fleet_status (
  vin TEXT PRIMARY KEY NOT NULL,
  data TEXT NOT NULL,
  checked_at INTEGER NOT NULL
);
