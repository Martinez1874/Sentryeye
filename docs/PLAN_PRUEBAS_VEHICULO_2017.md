# Plan de pruebas y compatibilidad — SentryAlert / Model S 2017

## Datos comunicados por el propietario
- Aplicación: SentryAlert
- Client ID público: `6fb59113-a49f-4c9a-8416-934614db0cca`
- Vehículo: Tesla Model S, año 2017
- Ordenador indicado: Intel Atom / MCU2
- Firmware indicado: 2026.38.6
- Ajuste en pantalla: Allow Third-Party App Data Streaming activado
- Dominio y callback declarados: `josephkarlsen.sytes.net` y `https://josephkarlsen.sytes.net/oauth/callback`

Estos datos describen la configuración comunicada, pero no equivalen a una respuesta real de Fleet API.

## Compatibilidad: qué sabemos y qué falta comprobar
Tesla anunció el 26-06-2025 que el firmware 2025.20 añadió Fleet Telemetry para Model S/X con ordenador Intel Atom. En esos vehículos no se requiere Virtual Key: el propietario debe activar el ajuste de transmisión en la pantalla. Tesla indica que `fleet_status` debe devolver un `fleet_telemetry_version` no nulo y `safety_screen_streaming_toggle_enabled=true`.

El firmware 2026.38.6 supera el mínimo indicado y el ajuste está activado según el propietario. Esto es prometedor para el vehículo.

**Hay una inconsistencia en la documentación oficial que debe resolverse mediante una prueba real:** la página de Vehicle Endpoints todavía enumera `unsupported_hardware: Pre-2018 Model S and X` para el endpoint `fleet_telemetry_config`, aunque el anuncio posterior declara soporte para Model S/X Intel Atom con firmware 2025.20. La página distingue además la ruta de configuración mediante Vehicle Command Proxy de la ruta JWS directa. No se debe afirmar compatibilidad definitiva basándose solo en el año, ni descartar el vehículo sin consultar su estado y el resultado de configuración con el flujo recomendado.

Fuentes oficiales:
- https://developer.tesla.com/docs/fleet-api/announcements
- https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-endpoints
- https://developer.tesla.com/docs/fleet-api/fleet-telemetry

## Pruebas reales a ejecutar cuando el propietario complete OAuth
1. Authorization Code por usuario, con scopes mínimos necesarios y validación de `state`.
2. Intercambio de código en servidor usando `https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token`.
3. Guardar tokens cifrados en backend; el refresh token es rotatorio/de un solo uso, por lo que cada token nuevo debe persistirse.
4. `GET /api/1/vehicles` para identificar el vehículo autorizado.
5. `POST /api/1/vehicles/fleet_status` para el VIN, revisar `safety_screen_streaming_toggle_enabled`, `firmware_version`, `fleet_telemetry_version` y `vehicle_command_protocol_required`.
6. Configurar Fleet Telemetry mediante el Vehicle Command Proxy recomendado y revisar respuesta, `skipped_vehicles`, `fleet_telemetry_config` y `fleet_telemetry_errors`.
7. Recibir un primer evento de telemetría antes de habilitar alertas reales en Android.

## Plan alternativo si Fleet Telemetry es rechazada
- Probar `GET /api/1/vehicles/{vin}/vehicle_data_cached`: no despierta el vehículo, pero devuelve solo un subconjunto y los timestamps pueden ser antiguos.
- Usar `GET /api/1/vehicles/{vin}/vehicle_data` solo bajo demanda controlada; Tesla desaconseja el sondeo repetido por coste y consumo/despertares.
- No prometer alertas instantáneas basadas en sondeo.

## Seguridad
- Client ID es público y puede estar en la configuración del cliente.
- Client Secret, refresh/access tokens y clave privada solo en el servidor/secrets manager.
- No subir secretos al repositorio ni al APK.
- El usuario debe autorizar personalmente su cuenta Tesla.

## Estado de implementación
La app Android del repositorio continúa siendo una interfaz prototipo. OAuth, backend, telemetría, persistencia y notificaciones no se consideran implementados hasta que pasen pruebas automatizadas y una prueba real con consentimiento del propietario.
