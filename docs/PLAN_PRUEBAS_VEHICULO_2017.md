# Plan de integración y pruebas — Model S 2017

## Perfil comunicado
- Aplicación: CentryAlert
- Client ID público: `6fb59113-a49f-4c9a-8416-934614db0cca`
- Vehículo de prueba: Model S, año 2017
- Ordenador indicado: Intel Atom
- Firmware indicado: 2026.38.6
- Dominio/callback declarados: `josephkarlsen.sytes.net` y `https://josephkarlsen.sytes.net/oauth/callback`

Los datos del vehículo y el estado de aprobación/dominio son declaraciones del propietario; no equivalen a una prueba de conectividad ni de compatibilidad de API.

## Compatibilidad: bloqueo que debe resolverse primero
Tesla documenta que la configuración Fleet Telemetry puede rechazar vehículos Model S/X anteriores a 2018 con `unsupported_hardware`. Por tanto, un Model S matriculado/fabricado en 2017 no debe darse por compatible con Fleet Telemetry solo por ejecutar firmware 2026.38.6 o por la descripción «Intel Atom».

La documentación también indica que Intel Atom Model S/X necesitan firmware 2025.20 o posterior para la compatibilidad de streaming. El firmware comunicado supera ese mínimo, pero no elimina la restricción de hardware pre-2018. La comprobación decisiva será consultar el estado de Fleet Telemetry y el resultado de configuración en el propio VIN; no se debe prometer streaming hasta obtener respuesta positiva.

## Estrategia de pruebas
1. **OAuth independiente del vehículo**
   - Usar Authorization Code para cada propietario.
   - Solicitar únicamente scopes necesarios, inicialmente `openid offline_access user_data vehicle_device_data`.
   - Validar `state` aleatorio en callback.
   - Intercambiar el código exclusivamente desde servidor en `https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token`.
   - Mantener Client Secret y refresh tokens en almacenamiento de servidor; nunca en APK, repositorio o chat.
   - Persistir cada refresh token nuevo: Tesla documenta que el refresh token es de un solo uso.

2. **Inventario del vehículo**
   - Llamar `GET /api/1/vehicles` y obtener el VIN desde la respuesta autorizada.
   - Consultar `GET /api/1/vehicles/{vin}` y `GET /api/1/vehicles/{vin}/fleet_status` (si está disponible para el vehículo).
   - Registrar `fleet_telemetry_version`, estado y errores devueltos. Un valor nulo o rechazo `unsupported_hardware` significa que no se puede activar Fleet Telemetry en ese vehículo.

3. **Si Fleet Telemetry no es compatible**
   - Evaluar `GET /api/1/vehicles/{vin}/vehicle_data_cached` para datos parciales sin despertar el coche.
   - Evaluar `GET /api/1/vehicles/{vin}/vehicle_data` solo bajo demanda y con control estricto de frecuencia; Tesla desaconseja el sondeo repetido.
   - Las alertas en segundo plano no pueden prometerse como instantáneas con el endpoint de consulta puntual. Habrá que definir una frecuencia prudente y mostrar claramente la antigüedad del dato.

4. **Criterios de aceptación**
   - OAuth completado con consentimiento real del propietario.
   - Vehículo visible en la lista autorizada.
   - Respuestas API correctas y datos con timestamp.
   - Compatibilidad Fleet Telemetry confirmada por el vehículo, o documentada como no disponible.
   - Tokens protegidos y renovación rotatoria probada.
   - Solo después, activar notificaciones Android reales.

## Datos que faltan para ejecutar pruebas reales
- Confirmación de que la pantalla del vehículo muestra «Allow Third-Party App Data Streaming» (si aparece).
- Resultado de `fleet_status` y/o de `fleet_telemetry_config` (eliminar VIN, tokens y datos personales antes de compartir).
- Confirmar región de cuenta/vehículo para elegir la audiencia Fleet API correcta.
- Client Secret debe configurarse directamente como secreto del servidor, nunca enviarse por chat.

## Estado actual del repositorio
La aplicación Android sigue siendo un prototipo visual. Este documento no significa que OAuth, Fleet API, almacenamiento de tokens ni notificaciones estén implementados o probados.
