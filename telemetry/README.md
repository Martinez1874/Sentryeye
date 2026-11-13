# Receptor de telemetría en tiempo real (Synology)

Tu Tesla envía al instante los cambios de **Centinela, alarma, movimiento y bloqueo** (y cada cierto tiempo batería,
temperaturas y neumáticos) a este receptor. El puente los reenvía a Cloudflare, que manda la notificación push al móvil.

```
Tesla ──(mTLS :8443)──▶ Synology: fleet-telemetry → mosquitto → puente ──▶ Cloudflare Worker ──▶ Firebase ──▶ móvil
                                   tesla-proxy (firma la configuración con tu clave privada; solo interno)
```

## Requisitos
- Synology con **Container Manager** (modelos Plus, x86 o ARM64).
- `josephkarlsen.sytes.net` apuntando a tu casa (DDNS activo).
- Certificado **Let's Encrypt** de ese dominio en DSM (Panel de control → Seguridad → Certificado).
- La **clave privada** de Tesla (`private-key.pem`) cuya pública ya registraste.

## Instalación

1. **Carpeta**: en File Station crea `docker/centryalert-telemetry` y copia dentro el contenido de esta carpeta
   `telemetry/` del repositorio (`docker-compose.yml`, `config/`, `bridge/`, `scripts/`, `.env.example`).
2. **Clave privada**: crea la subcarpeta `keys/` y copia tu `private-key.pem` dentro con ese nombre exacto.
3. **.env**: copia `centryalert.env.example` como `centryalert.env` y rellena `BRIDGE_SECRET` con el mismo valor que pondrás en Cloudflare.
4. **Certificado**: DSM → Panel de control → **Programador de tareas** → Crear → Tarea programada → Script definido por el usuario:
   - Usuario: **root** · Programación: **diaria**
   - Script: `sh /volume1/docker/centryalert-telemetry/scripts/copy-dsm-cert.sh josephkarlsen.sytes.net`
   - Guárdala, selecciónala y pulsa **Ejecutar** una vez. Debe crear `certs/` con `fullchain.pem`, `privkey.pem` y `ca.pem`.
5. **Contenedores**: Container Manager → **Proyecto** → Crear → Ruta: `/docker/centryalert-telemetry` →
   «Usar docker-compose.yml existente» → Siguiente → Hecho. Arrancan 4 contenedores (+1 que solo crea un certificado interno y se detiene).
6. **Router**: redirige el puerto **TCP 8443 externo → IP del Synology, puerto 8443**.

## Comprobaciones
- Container Manager → `centryalert-bridge` → Registro: debe salir `Conectado a MQTT` y, en unos minutos,
  `Configuración de telemetría …XXXX: ACEPTADA`.
- Al bloquear/desbloquear el coche: `Alerta LOCKED …XXXX → 1 notificaciones`.
- Desde fuera de casa (datos móviles): `https://josephkarlsen.sytes.net:8443` debe responder (aunque sea con error de certificado de cliente): significa que el puerto está abierto.

## Seguridad
- Solo se publica el puerto 8443 (el del coche). MQTT y el proxy de Tesla **no** son accesibles desde Internet.
- `keys/`, `certs/`, `data/` y `centryalert.env` nunca deben subirse a GitHub (están en `.gitignore`).
