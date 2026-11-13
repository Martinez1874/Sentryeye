# CentryAlert (SentryAlert)
Aplicación Android comunitaria para consultar información y recibir avisos de vehículos Tesla mediante autorización individual de cada propietario.

## Estado
**0.2.0-dev.** Interfaz CentryAlert (Inicio, Alertas, Historial, Ajustes), vinculación OAuth con conexión automática, lectura real del vehículo vía Fleet API a través del Worker, alertas por sondeo (~15 min) y exportación CSV.

Antes de que funcione hay que completar la configuración de Tesla y del Worker: ver **[docs/PUESTA_EN_MARCHA_TESLA.md](docs/PUESTA_EN_MARCHA_TESLA.md)**.

## Compilar
El workflow de GitHub Actions compila una APK debug en cada push a main. También puede iniciarse desde Actions → Build Android APK → Run workflow.

## Arquitectura prevista
- Android: interfaz, preferencias, permisos y notificaciones locales.
- Tesla OAuth: cada propietario autoriza su propia cuenta.
- Cloudflare Worker: intercambio de códigos y renovación de tokens con el secreto de la aplicación protegido en servidor.
- Tokens y datos separados por usuario.

## Requisitos pendientes para la integración real
1. Aprobación y credenciales Tesla Developer (Client ID/Secret).
2. Dominio HTTPS y callback OAuth registrado.
3. Configurar Worker con secreto en variables seguras.
4. Implementar callback, validación state, intercambio y refresh rotatorio.
5. Implementar llamadas Fleet API, gestión de coste/cuotas y notificaciones en segundo plano.
6. Pruebas reales en dispositivos y con autorización de propietario.

No incluir Client Secret, tokens, claves privadas ni datos personales en el repositorio ni en el APK.
