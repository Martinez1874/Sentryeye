# Raspberry Pi Box Car SentryEye · la Raspberry Pi del coche

La Raspberry Pi va en el USB de la guantera del Tesla y hace tres cosas:

1. **Es la memoria USB del coche.** El coche graba en ella la dashcam y el Centinela.
2. **Detecta cada evento guardado** (Centinela o el botón de grabar de la dashcam) y prepara un vídeo corto de aviso, un vídeo por cámara y un mosaico.
3. **Envía los avisos y los vídeos** a tu servidor SentryEye (`https://tu-dominio:6333`) y, si quieres, directamente por Telegram. Envía por el pen USB 4G/5G o por una wifi guardada. Los sube una sola vez, en trozos que se reanudan si se corta la conexión. Si no hay conexión, esperan en la Pi.

No envía nada al coche: solo lee lo que el coche graba.

## Qué necesitas

- **Raspberry Pi 4** (tiene el USB-C para el coche y USB-A libres para el pen).
- **Tarjeta microSD de 128 GB o más**, tipo «High Endurance».
- **Pen USB 4G/5G con SIM.** Los HiLink funcionan solos; los demás se configuran con el APN en el menú.
- **Cable USB-C (Pi) a USB-A (coche)** al USB de la guantera.

## Instalación desde cero

1. Graba **Raspberry Pi OS Lite (64 bits)** con Raspberry Pi Imager. En los ajustes activa SSH, pon usuario y contraseña, y añade la wifi de tu casa (solo para instalar).
2. Copia esta carpeta a la Pi y entra por SSH:
   ```
   scp -r box-car-sentryeye pi@IP-DE-LA-PI:
   ssh pi@IP-DE-LA-PI
   cd box-car-sentryeye
   sudo bash setup.sh
   ```
   Opcional: `--server https://tu-dominio:6333 --token TOKEN` (lo copias del panel, en Cámaras → Configuración → Raspberry Pi Box Car SentryEye), `--apn internet`, `--size 64G` (memoria del coche; por defecto, 75 % de la tarjeta) y `--ap-pass otraclave` (contraseña de la wifi de la Box Car).
3. `sudo reboot` y conéctala al USB de la guantera.

## El menú interno de la Box Car

Al arrancar, la Box Car crea su propia wifi:

| | |
|---|---|
| Red | `SentryEye-XXXX` (las 4 últimas cifras del número de serie de la Pi) |
| Contraseña | `sentryeye` (o la de `--ap-pass`) |
| Menú interno (navegador) | **http://192.168.50.1**: usuario `caja` y la misma contraseña |
| Menú interno (SSH) | `ssh pi@192.168.50.1` y después `sudo sentryeye` |

Los dos menús tienen lo mismo:

**Estado**: si el coche está conectado; tamaño y espacio libre de la memoria USB del coche; eventos por enviar; si hay internet y por dónde sale (pen USB o wifi); wifi actual; operador y señal del pen USB; temperatura.

**1 · Dónde enviar los vídeos y avisos**
- **Servidor SentryEye**: dirección y token. Al guardar lo prueba. Si el servidor usa su certificado propio, lo fija y enseña la huella para compararla con la del panel (Servidor → Puerto único).
- **Telegram directo desde la Box Car**: token del bot y chat(s). Elige *solo si el servidor no responde* o *siempre*. Con *siempre*, el aviso y el vídeo llegan al momento además de por el servidor.
- **Por qué red enviar al servidor**: *cualquiera* (pen USB o wifi) o *solo wifi*. Con *solo wifi* espera a llegar a una wifi guardada para ahorrar datos; los avisos de Telegram directo salen igual por el pen.

**2 · Qué grabaciones enviar**: Centinela y dashcam (enviar sí/no, calidad, duración), vídeo corto de aviso, vídeo completo, aviso de poco espacio y nombre del coche. Lo que dejes en «del servidor» se toma de Cámaras → Configuración.

**3 · Pen USB 4G/5G**: HiLink (funciona solo) o módem con **APN, usuario, contraseña y PIN de la SIM**. Enseña el modelo, el operador, la red (4G/5G) y la señal, y avisa si la SIM pide el PIN.

**4 · Wifi**
- **Wifis guardadas para enviar** (hasta 3: casa, garaje, el móvil…), con la lista de wifis cercanas para elegir.
- **Modo**:
  - *Automático* (por defecto): la Box Car tiene su wifi propia. Cuando nadie está conectado a ella, cada 10 minutos prueba las wifis guardadas. Si conecta, envía por ahí, y si la pierde vuelve a su wifi propia.
  - *Solo wifi propia*: envía siempre por el pen USB.
  - *Siempre a una wifi guardada*: si no hay ninguna al alcance, vuelve a la propia y reintenta cada 5 minutos.
- Nombre y contraseña de la **wifi propia**.

**5 · Memoria USB del coche**: tamaño y espacio libre. Se puede crear de nuevo con otro tamaño, lo que **borra las grabaciones** y pide escribir BORRAR para confirmar.

**Herramientas**: contraseña del menú, reiniciar el servicio (reenvía lo pendiente), actualizar desde el servidor, ver el registro, reiniciar y apagar.

Mientras no tenga servidor configurado, la Box Car sigue siendo la memoria USB del coche: el coche graba igual y los eventos se envían cuando la configures.

## En el coche

Ajustes → Seguridad → **Dashcam** y **Centinela** activados. Debe salir el punto rojo en el icono de la cámara.

## Archivos

- Programa: `/opt/sentryeye-box/`
- Configuración: `/etc/sentryeye-box/config.json` (y `server.pem`, el certificado fijado del servidor)
- Memoria del coche: `/backingfiles/cam_disk.bin`
- Registro: `journalctl -u sentryeye-box -f`
- Servicios: `sentryeye-usb`, `sentryeye-box`, `sentryeye-portal`, `sentryeye-wifi`
