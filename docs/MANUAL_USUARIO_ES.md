# Manual de usuario SentryAlert (versión de preparación)

> **Estado actual:** la versión 0.1.0-dev del repositorio es un prototipo de interfaz. Todavía no implementa el inicio de sesión OAuth ni las llamadas a Fleet API; por tanto, aún no puede vincular vehículos ni emitir alertas reales. Este manual describe el proceso previsto y se actualizará cuando la integración esté probada.

## Enlaces directos
- [Portal Tesla Developer](https://developer.tesla.com/)
- [Documentación Fleet API](https://developer.tesla.com/docs)
- [Third-Party Tokens: autorización de propietarios](https://developer.tesla.com/docs/fleet-api/authentication/third-party-tokens)
- [Autenticación y scopes](https://developer.tesla.com/docs/fleet-api/authentication/overview)
- [Revocar permisos de aplicaciones](https://auth.tesla.com/user/revoke/consent)
- [Repositorio SentryAlert](https://github.com/Martinez1874/SentryAlert)
- [Compilaciones APK](https://github.com/Martinez1874/SentryAlert/actions)

## Para cada propietario
1. Instala el APK distribuido por el administrador desde el canal privado verificado.
2. Abre SentryAlert y pulsa **Vincular cuenta Tesla**.
3. Inicia sesión solamente en el dominio oficial de Tesla que abra el flujo OAuth.
4. Completa la autenticación multifactor si Tesla la solicita.
5. Revisa los permisos y autoriza la aplicación.
6. Vuelve a SentryAlert y comprueba el estado de conexión.
7. En **Ajustes**, selecciona modelo, color, tema y umbral de batería.
8. En Android, abre Información de la aplicación → Notificaciones y permite las notificaciones y su visualización en pantalla bloqueada.
9. En Batería, permite actividad en segundo plano o selecciona Sin restricciones si el fabricante lo permite.
10. Cuando la integración esté habilitada, realiza una prueba segura y comprueba el aviso y el Historial.

**Seguridad:** nunca introduzcas tu contraseña Tesla en un formulario propio de SentryAlert ni compartas códigos MFA, tokens o capturas con datos personales. Cada usuario concede su propio consentimiento; no se comparten tokens entre usuarios.

## Notificaciones en pantalla bloqueada
Android debe permitir las notificaciones de SentryAlert y su actividad en segundo plano. Algunos fabricantes limitan procesos para ahorrar batería. Incluso con permisos correctos, no se puede prometer que todos los eventos lleguen al instante: depende de la API, conectividad, ahorro energético y del mecanismo de actualización implementado. La app no sustituye a las alertas de seguridad oficiales del vehículo.

## Personalización
En **Ajustes → Personalización** se podrá seleccionar el modelo (Model S, Model 3, Model X, Model Y u otros incluidos en la versión), el color, el tema y el porcentaje de batería baja. Estos cambios son visuales y no alteran el vehículo.

## Para el administrador
Tesla documenta un flujo OAuth `authorization_code` para aplicaciones de terceros. El propietario concede acceso individual a la aplicación. El intercambio del código requiere `client_secret` en el servidor; nunca debe incluirse en el APK ni en GitHub. El endpoint de token documentado es `https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token`. Los refresh tokens son rotatorios/de un solo uso: guardar cada nuevo refresh token inmediatamente.

Solicitar solamente scopes necesarios: `openid`, `offline_access` y `vehicle_device_data` como base; añadir `vehicle_location` solo si una función de ubicación concreta lo necesita y se ha implementado. Consultar las condiciones de onboarding de Tesla y no inventar datos legales o empresariales.

### Documentación técnica
- [Onboarding de Fleet API](https://developer.tesla.com/docs/fleet-api/getting-started)
- [Third-Party Tokens](https://developer.tesla.com/docs/fleet-api/authentication/third-party-tokens)
- [Virtual Keys](https://developer.tesla.com/docs/fleet-api/virtual-keys/overview)
- [Fleet Telemetry](https://developer.tesla.com/docs/fleet-api/fleet-telemetry)
- [Regiones y países](https://developer.tesla.com/docs/fleet-api/getting-started/regions-countries)
- [FAQ](https://developer.tesla.com/docs/fleet-api/support/faq)

## Limitaciones y seguridad
- Las señales disponibles varían según vehículo, firmware, región y permisos.
- Las notificaciones en segundo plano requieren implementación y pruebas Android reales.
- Las tareas periódicas de Android no garantizan ejecución exacta ni entrega instantánea.
- No utilizar SentryAlert como sistema de alarma, emergencia o seguridad crítica.
