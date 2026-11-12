# SentryAlert Cloudflare Worker

## Endpoints
- GET /health — liveness check.
- POST /v1/devices — creates a device identity and returns its bearer token once. The Android app must store it using Android Keystore-backed encryption.
- GET /v1/me — validates the device bearer token.
- GET /oauth/start — requires `Authorization: Bearer <device_token>` and starts Tesla authorization-code consent tied to that device.
- GET /oauth/callback — validates one-time state, exchanges the code server-side, and stores the token response encrypted with AES-256-GCM in D1.

## Required D1 migration
Apply `migrations/0001_oauth_storage.sql` and `migrations/0002_device_identity.sql` to the existing `centryalert-db` database. They create only `sentry_*` tables and do not alter existing application tables.

## Required Worker variables/secrets
Plaintext variables:
- `TESLA_CLIENT_ID`
- `TESLA_REDIRECT_URI` (must exactly match Tesla Developer)
- `TESLA_AUDIENCE` (use the Fleet API audience for the vehicle's region)

Secrets (never commit them):
- `TESLA_CLIENT_SECRET`
- `CENTRYALERT_ENCRYPTION_KEY` (existing 32-byte base64 key)

## Important limitations
This is the first OAuth backend milestone, not a production multi-user release. The generated owner ID is server-side and credentials are not exposed by any endpoint. The device identity is a first pairing primitive, not proof of a human account. Device registration is currently open and must be rate-limited / protected before public release. Android must persist the returned bearer token in Android Keystore-backed encrypted storage. Token refresh rotation, user-facing unlink/revocation and account recovery are not implemented yet. Do not release this as a public multi-user service until these controls are complete.
