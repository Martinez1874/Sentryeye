# Puesta en marcha de la conexión con Tesla

## Por qué no conectaba (diagnóstico de la versión 0.1.0)

1. **`redirect_uri` distinto del registrado en Tesla.** El Worker envía
   `https://centryalert-api.jose-martinez1874.workers.dev/oauth/callback`, pero en
   Tesla Developer solo está registrado `https://josephkarlsen.sytes.net/oauth/callback`.
   Tesla rechaza la autorización en su propia página y nunca vuelve a la app.
2. **Allowed origin y dominio partner.** El origen permitido es `josephkarlsen.sytes.net`,
   que no es el dominio del Worker. Para usar la Fleet API hay que registrar la app
   (`POST /api/1/partner_accounts`) con un dominio que coincida con un *allowed origin*
   y que publique la clave pública en `/.well-known/appspecific/com.tesla.3p.public-key.pem`.
   Sin ese registro todas las llamadas devuelven **412**.
3. **No había ninguna llamada a la Fleet API.** El backend guardaba el token pero nunca pedía
   datos del vehículo (`vehicle_data_available: false` fijo) ni renovaba el token
   (caduca a las ~8 h y el refresh token es de un solo uso).

## Pasos (una sola vez)

### 1. Tesla Developer (developer.tesla.com → tu app)
- **Allowed Origin(s):** añade `https://centryalert-api.jose-martinez1874.workers.dev`
- **Allowed Redirect URI(s):** añade `https://centryalert-api.jose-martinez1874.workers.dev/oauth/callback`
- Scopes: *Vehicle Information* y *Vehicle Location*.

### 2. Clave pública
```bash
openssl ecparam -name prime256v1 -genkey -noout -out private-key.pem
openssl ec -in private-key.pem -pubout -out public-key.pem
```
Guarda `private-key.pem` fuera del repositorio. Copia el contenido de `public-key.pem` en el
Worker como variable `TESLA_PUBLIC_KEY_PEM` (Cloudflare → Worker → Settings → Variables).
El Worker la sirve en `https://centryalert-api.jose-martinez1874.workers.dev/.well-known/appspecific/com.tesla.3p.public-key.pem`.

### 3. Secretos y migración
```bash
cd worker
npx wrangler secret put TESLA_CLIENT_SECRET
npx wrangler secret put CENTRYALERT_ENCRYPTION_KEY   # si no existe ya
npx wrangler secret put ADMIN_TOKEN                  # cadena aleatoria larga (>= 24 caracteres)
npx wrangler d1 migrations apply centryalert-db --remote
npx wrangler deploy
```

### 4. Registro partner en la región EU
```bash
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" \
  https://centryalert-api.jose-martinez1874.workers.dev/admin/register-partner
curl -H "Authorization: Bearer $ADMIN_TOKEN" \
  https://centryalert-api.jose-martinez1874.workers.dev/admin/diagnostics
```
`diagnostics` debe mostrar `partner_registered_in_region: true`.

### 5. En el móvil
Instala el APK, pulsa **Vincular cuenta Tesla**, inicia sesión y autoriza. Al volver, la app
se conecta sola, programa la sincronización y pide permiso de notificaciones.

## Cómo funcionan las alertas
- La app consulta `/v1/vehicle/summary` cada ~15 min con WorkManager (mínimo de Android) y al abrirla.
- El Worker no despierta el coche: si está dormido usa `vehicle_data_cached` o la última foto guardada,
  y si está aparcado e inactivo espera 25 min entre lecturas en vivo para dejarle dormir.
- La app compara cada lectura con la anterior y genera: carga iniciada/finalizada/detenida,
  bloqueo/desbloqueo, puertas y maleteros, Modo Centinela, climatización, batería baja y cambio de ubicación.
- **Limitación:** “Alarma de seguridad / movimiento detectado” en tiempo real no está disponible por sondeo.
  Requiere Fleet Telemetry (servidor propio con TLS que reciba el streaming del coche), que no puede
  ejecutarse en un Cloudflare Worker. Ver `PLAN_PRUEBAS_VEHICULO_2017.md`.
- Cada lectura en vivo consume créditos de la Fleet API.
