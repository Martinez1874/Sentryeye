# SentryEye 1.0 · servidor de monitorización y avisos

SentryEye **solo recibe** la telemetría que el Tesla envía por su cuenta y te avisa: por la app, Telegram, WhatsApp y llamadas de WhatsApp. **No envía nada al coche**: ni órdenes, ni clima, ni carga, ni Centinela, y no lo despierta.

Todo entra por **un solo puerto: 6333**.

```
Tesla ──(telemetría)──────────────┐
Móvil / navegador ──(https)───────┤
Box Car (Raspberry Pi + 4G) ──────┼──► router :6333 ──► servidor :6333
Telegram / WhatsApp (salientes)   │        ├─ coche → receptor oficial de Tesla (interno)
                                  │        └─ resto → panel, app, Box Car y webhooks
En casa: http://IP-DEL-SERVIDOR:6333 (y el 8787 solo para que la app encuentre el servidor)
```

## Qué hay en este paquete

| | |
|---|---|
| `docker-compose.yml` | Synology (Container Manager → Proyecto) |
| `docker-compose.raspberry.yml` + `instalar-raspberry.sh` | Raspberry Pi |
| `bridge/` | el programa (lo construye Docker) |
| `data/` | **carpeta de datos ya creada** (no hace falta crearla a mano) |
| `grabaciones/` | vídeos en la Raspberry Pi (Cámaras → NAS) |

La app de Android (`SentryEye-1.0.apk`) y la Raspberry Pi Box Car SentryEye (`Raspberry-Pi-Box-Car-SentryEye-1.0.zip`) van aparte.

## Instalación limpia

No se configura nada en la consola. La primera vez que abres el servidor sale una **ventana de instalación**, y después no vuelve a salir.

### Synology
1. Con File Station sube el zip a `/docker` y descomprímelo. Renombra la carpeta `servidor` a `sentryeye`. La carpeta `data` ya va dentro.
2. Container Manager → **Proyecto** → **Crear** → ruta `/docker/sentryeye` → «Usar docker-compose.yml existente» → Hecho.
3. Abre **http://IP-DEL-SYNOLOGY:6333** desde tu red.

### Raspberry Pi
```
scp ~/Downloads/SentryEye-servidor-1.0.zip pi@IP-DE-LA-PI:~
ssh pi@IP-DE-LA-PI
sudo apt install -y unzip && unzip SentryEye-servidor-1.0.zip && cd servidor
sudo bash instalar-raspberry.sh
```
Después abre **http://IP-DE-LA-PI:6333** desde tu red.

### La ventana de instalación
1. **Contraseña del administrador** (usuario `admin`).
2. **Tu dirección** (DDNS o dominio) y, opcional, un segundo nombre solo para el coche.
3. **Comprobación del router**, automática:
   - tu dirección apunta a tu IP pública;
   - el puerto 6333 está abierto desde Internet (servicio externo portchecker.io);
   - ese puerto llega a **este** servidor (se conecta a sí mismo por tu IP pública con un código de un solo uso; algunos routers no lo permiten desde dentro y sale «!», que no es un error).

   Si falla algo, te dice qué redirección crear: `TCP 6333 → IP-del-servidor:6333`.
4. **Instalar**: guarda todo y se reinicia solo.
5. **Resumen**: direcciones, reglas del router, datos para developer.tesla.com (con botón de copiar), token de la Box Car y el **script de la Raspberry Pi Box Car SentryEye** (`box-car-sentryeye-instalar.sh`).

La ventana solo funciona desde la red de casa. Para cambiar la dirección más tarde: Servidor → «Cambiar dirección (asistente)».

## Router

- **TCP 6333 → servidor:6333**, siempre.
- **TCP 443 → servidor:6333** solo en dos casos:
  - un momento, mientras haces los pasos 2, 3 y 6 de Tesla, porque Tesla descarga tu clave pública siempre por el 443;
  - siempre, si quieres escribirle al bot de WhatsApp, porque Meta no acepta puertos en el webhook.
- El **8787 no se abre**: es solo para que la app encuentre el servidor en casa.

## Certificado

- **Synology:** usa el certificado de Let's Encrypt del DSM. En Panel de control → Seguridad → Certificado márcalo como **predeterminado**; ya está puesto en `docker-compose.yml`.
- **Raspberry Pi:** `sudo bash instalar-raspberry.sh --domain tu-dominio --letsencrypt tu@correo`. Necesita el puerto 80 abierto solo al emitirlo y al renovarlo.
- **Sin Let's Encrypt:** SentryEye usa su propio certificado. El navegador avisa la primera vez. La app 1.0 y la Raspberry Pi Box Car SentryEye lo aceptan fijando su huella SHA-256 (sale en Servidor → Puerto único).

## Conectar con Tesla (panel → Servidor)

| Paso | |
|---|---|
| 1 | En developer.tesla.com, aplicación con **Allowed Origins** `https://tu-dominio` y `https://tu-dominio:6333`, **Redirect URI** `https://tu-dominio:6333/oauth/callback` y **permisos** solo *Vehicle Information* y *Vehicle Location*. |
| 2 | Con 443 → 6333 puesto, comprueba que se ve la clave pública. |
| 3 | Registrar el dominio en Tesla. |
| 4 | Conectar con Tesla. |
| 5 | Elegir el coche. |
| 6 | `tesla.com/_ak/tu-dominio` en el móvil, junto al coche: aceptar la llave virtual. Tesla la exige para la telemetría; no se usa para órdenes. Después puedes quitar el 443. |
| 7 | Activar telemetría. El coche enviará sus datos a `TU-DOMINIO:6333`. |
| 8 | Consultar estado hasta ver *Sincronizada: sí*. |
| 9 | Vincular la app del móvil. |

SentryEye pide **siempre la telemetría completa**: km, batería, autonomía, límite, cargas, temperaturas, posición, Centinela, puertas, cerraduras, marcha y alertas. En Servidor → **«Datos que llegan del coche»** ves cada dato con su último valor y cuándo llegó. El coche envía cada dato cuando está despierto y cuando cambia.

## App de Android (SentryEye 1.0)

1. Instala `SentryEye-1.0.apk`. Si tenías una versión anterior de SentryEye/SentryAlert instalada, **desinstálala antes**: esta lleva otra firma. Las próximas actualizaciones ya se instalarán encima.
2. Abre el panel en el móvil → Servidor → paso 9 → **«Vincular la app SentryEye»**. El enlace lleva la dirección, el token y la huella del certificado.
3. Concede los permisos que pide (notificaciones, segundo plano, sin restricciones de batería) para que los avisos lleguen con la app cerrada.

La app recibe los avisos al instante por `https://tu-dominio:6333`, dentro y fuera de casa.

## Menú principal

- **Pantalla:** la pantalla del coche (ruta, velocidad, carga, avisos y estado) aquí mismo. **«Personalizar el coche»**, debajo del coche, cambia modelo, foto y color. «Pantalla completa» la abre a toda pantalla.
- **Ubicación**, **Carga** (km restantes y límite arriba; estadísticas de carga y batería), **Seguridad** (avisos) y **Cámaras**.
- **Diario**, **Usuarios**, **Consultar**, **Mantenimiento**, **Ajustes** y **Servidor**.

## Avisos

- **Ajustes → Alertas:** cada aviso con sus columnas App, Telegram, WhatsApp y Llamada.
- **Cámaras → Configuración → Destinos:** Telegram, WhatsApp (Meta), llamadas automáticas, NAS y Dropbox.
- **Bot de WhatsApp:** consultas `estado`, `ubicacion`, `video`, `caja`, `llamadas`, `silencio`, `ayuda`.

## Raspberry Pi Box Car SentryEye

Usa el script `box-car-sentryeye-instalar.sh` del resumen de instalación, o el paquete **Raspberry-Pi-Box-Car-SentryEye-1.0**. Tiene su propia wifi y menú interno (http://192.168.50.1): servidor, Telegram directo, qué grabaciones enviar, pen USB 4G/5G (APN, PIN), wifis guardadas y memoria USB del coche.

## Problemas frecuentes

- **«usa https:// en este puerto»** → desde fuera entra con `https://tu-dominio:6333`.
- **El coche no se conecta** → comprueba el 6333 desde fuera, mira `docker logs sentryeye-telemetry` y prueba con un segundo nombre para el coche (Servidor → «Cambiar dirección»). Después repite el paso 7.
- **Registro del servidor** → `docker logs -f sentryeye`.
- **Copia de seguridad** → la carpeta `data/`. Contiene la clave privada de Tesla: si la pierdes, hay que repetir los pasos 3, 6 y 7.
