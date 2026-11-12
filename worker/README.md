# SentryAlert Cloudflare Worker

## Endpoints
- GET /health — liveness check.
- GET /oauth/start — starts Tesla authorization-code consent.
- GET /oauth/callback — validates one-time state, exchanges the code server-side, and stores the token response encrypted with AES-256-GCM in D1.

## Required D1 migration
Apply `migrations/0001_oauth_storage.sql` to the existing `centryalert-db` database. It creates only the two `sentry_*` tables and does not alter existing tables.

## Required Worker variables/secrets
Plaintext variables:
- `TESLA_CLIENT_ID`
- `TESLA_REDIRECT_URI` (must exactly match Tesla Developer)
- `TESLA_AUDIENCE` (use the Fleet API audience for the vehicle's region)

Secrets (never commit them):
- `TESLA_CLIENT_SECRET`
- `CENTRYALERT_ENCRYPTION_KEY` (existing 32-byte base64 key)

## Important limitations
This is the first OAuth backend milestone, not a production multi-user release. The generated owner ID is server-side and credentials are not exposed by any endpoint. A real app-user authentication/session layer and account-to-owner binding must be implemented before multiple users can connect or retrieve vehicle data. Token refresh rotation and revocation are not implemented yet. Do not expose this OAuth start URL as a public multi-user sign-in until that layer exists.
