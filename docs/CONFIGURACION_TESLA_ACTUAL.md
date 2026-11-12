# Configuración Tesla Developer actual — SentryAlert

## Configuración facilitada por el propietario
- Open source contribution: No
- OAuth grants: client_credentials, authorization_code
- Allowed origin: https://josephkarlsen.sytes.net
- Redirect URI: https://josephkarlsen.sytes.net/oauth/callback
- Allowed return URLs: none
- Current app name: Josepheye
- Current description/purpose: Personal security alerts for my own vehicle using Fleet Telemetry

## Evaluación
Los grants authorization_code y client_credentials están habilitados. Para usuarios particulares que autorizan sus propios vehículos, el flujo documentado es authorization_code / third-party token. client_credentials se utiliza para partner/application-level operations; no sustituye el consentimiento individual del propietario ni debe utilizarse como token universal para consultar coches personales.

La descripción actual solo cubre el vehículo personal del solicitante. No debe asumirse que autoriza una distribución comunitaria. Antes de permitir que otras personas conecten sus coches, solicitar a Tesla confirmación/aprobación del cambio de finalidad y del modelo multiusuario. Si el panel permite editar nombre, descripción y purpose, proponer SentryAlert y una descripción veraz; si no, consultar a Tesla Support o enviar una nueva solicitud según sus instrucciones. No inventar datos empresariales.

## Propuesta de nombre y finalidad (solo tras confirmación de Tesla)
Name: SentryAlert

Description:
Community Android application providing Tesla vehicle status monitoring and configurable mobile notifications. Each vehicle owner independently authorizes access to their own Tesla account.

Purpose:
Allow individual Tesla owners to receive configurable vehicle status and event notifications on their Android devices. Each user grants and can revoke access independently. The application does not share credentials or vehicle data between users.

## URLs
Keep the allowed origin only if this domain remains the actual application domain and hosts the Tesla public key:
https://josephkarlsen.sytes.net

Keep this redirect URI only if the OAuth backend implements this exact HTTPS callback:
https://josephkarlsen.sytes.net/oauth/callback

The redirect_uri sent to /authorize and the redirect_uri used in the authorization_code token exchange must match exactly. Do not change one without changing the other and the Tesla dashboard entry.

Allowed return URLs can remain empty for the standard authorization_code callback flow unless Tesla's dashboard or a later logout/return workflow explicitly requires one.

## Required domain setup
Host the PEM-encoded EC public key at:
https://josephkarlsen.sytes.net/.well-known/appspecific/com.tesla.3p.public-key.pem

Keep the private key secret. Complete the Tesla Fleet API partner registration for each operating region. Verify the registered domain and key before onboarding users.

## Security / implementation notes
- Never put Client Secret or private key in Android APK, GitHub, screenshots or chat.
- Use authorization_code for each user's individual consent.
- Store each user's tokens separately; refresh tokens rotate and the newly issued refresh token must be persisted.
- Keep the server-side token exchange in the Worker/backend.
- Request only scopes actually required. vehicle_location should be optional unless location features are implemented.
- client_credentials is not a universal personal-vehicle token. Do not share a single token among all app users.
- Do not claim community use is approved until Tesla confirms it.

## Official documentation
- https://developer.tesla.com/
- https://www.tesla.com/developer-docs
- https://developer.tesla.com/docs/fleet-api/authentication/third-party-tokens
- https://developer.tesla.com/docs/fleet-api/authentication/overview
- https://developer.tesla.com/docs/fleet-api/getting-started
- https://developer.tesla.com/docs/fleet-api/endpoints/partner-endpoints
- https://developer.tesla.com/docs/fleet-api/virtual-keys/overview
