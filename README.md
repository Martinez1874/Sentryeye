# SentryAlert

App Android de avisos para tu Tesla que funciona **directamente con tu servidor SentryEye** (el servidor de telemetría que tienes en tu NAS). No usa Cloudflare ni ningún otro servidor intermedio: ningún dato pasa por terceros.

## Estado
**1.0.0.** Inicio, Alertas, Historial y Ajustes. Lee el estado del coche desde SentryEye y recibe sus avisos de seguridad (intrusión, alarma, Centinela, alertas del coche). Exporta a CSV.

## Cómo se conecta
1. Actualiza SentryEye a la 1.0.0 (necesita el endpoint `/api/v1/summary`).
2. En SentryEye, ve a **Servidor → «Vincular la app»** y abre en el móvil el enlace **«Vincular la app nativa»**: la app se conecta sola.
3. También puedes pulsar **«Conectar con SentryEye»** en la app y escribir la dirección del servidor y el token de la app.

El token se guarda cifrado con el Android Keystore. Si lo regeneras en SentryEye, vuelve a vincular la app.

## Qué usa del servidor
| Endpoint | Para qué |
|---|---|
| `GET /api/v1/info` | Comprobar la dirección y el token al vincular |
| `GET /api/v1/summary` | Estado del coche (batería, autonomía, carga, cierre, puertas, Centinela, clima, ubicación) |
| `GET /api/v1/events?after=ID` | Avisos nuevos detectados por SentryEye |

Todas las peticiones llevan `Authorization: Bearer <token de la app>`.

## Frecuencia
La app consulta el servidor al abrirla y en segundo plano cada 15 minutos aproximadamente (el mínimo de Android). Para avisos instantáneos usa la app SentryEye, que recibe el directo del servidor.

## Compilar
El workflow de GitHub Actions compila una APK debug en cada push a `main` (o desde Actions → Build Android APK → Run workflow).

No incluir tokens, claves privadas ni datos personales en el repositorio ni en el APK.
