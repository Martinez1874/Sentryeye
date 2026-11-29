#!/bin/bash
# Raspberry Pi Box Car SentryEye: instalación desde cero en la Raspberry Pi 4 del coche
# (Raspberry Pi OS Lite 64 bits, Bookworm o posterior).
#
# La Pi hace de memoria USB del Tesla (dashcam y Centinela) por su USB-C, detecta cada evento guardado y envía
# los vídeos y los avisos a tu servidor SentryEye (puerto 6333) por el módem 4G/5G.
# Tras instalarla crea SU PROPIA WIFI para configurarla: SentryEye-XXXX · contraseña sentryeye · http://192.168.50.1
#
#   sudo bash setup.sh                                         (se configura después desde su wifi o con «sudo sentryeye»)
#   sudo bash setup.sh --server https://dominio:6333 --token TOKEN [--size 64G] [--apn internet] [--ap-pass clave]
set -e
SERVER=""; TOKEN=""; SIZE=""; APN=""; APPASS="sentryeye"
while [ $# -gt 0 ]; do
  case "$1" in
    --server) SERVER="$2"; shift 2;;
    --token) TOKEN="$2"; shift 2;;
    --size) SIZE="$2"; shift 2;;
    --apn) APN="$2"; shift 2;;
    --ap-pass) APPASS="$2"; shift 2;;
    *) echo "Opción desconocida: $1"; exit 1;;
  esac
done
[ "$(id -u)" = "0" ] || { echo "Ejecuta con sudo: sudo bash setup.sh"; exit 1; }
[ ${#APPASS} -ge 8 ] || { echo "--ap-pass debe tener al menos 8 caracteres"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST=/opt/sentryeye-box
ETC=/etc/sentryeye-box
IMG_DIR=/backingfiles
IMG=$IMG_DIR/cam_disk.bin
SERIAL=$(tr -d '\0' < /proc/device-tree/serial-number 2>/dev/null | tail -c 4 | tr 'a-f' 'A-F')
SSID="SentryEye-${SERIAL:-Box}"

echo "== 1/8 Paquetes (ffmpeg, python3, NetworkManager, menú)"
apt-get update -qq
apt-get install -y -qq ffmpeg python3 dosfstools util-linux network-manager modemmanager usb-modeswitch whiptail iw rfkill > /dev/null
timedatectl set-timezone Europe/Madrid || true

echo "== 2/8 País de la wifi (España) y wifi desbloqueada"
command -v raspi-config >/dev/null && raspi-config nonint do_wifi_country ES || true
rfkill unblock wifi || true
systemctl enable --now NetworkManager > /dev/null 2>&1 || true

echo "== 3/8 Modo USB «memoria» por el USB-C (dwc2)"
BOOT=/boot/firmware; [ -d $BOOT ] || BOOT=/boot
grep -q "^dtoverlay=dwc2" $BOOT/config.txt || printf "\n[all]\ndtoverlay=dwc2,dr_mode=peripheral\n" >> $BOOT/config.txt
grep -q "modules-load=dwc2" $BOOT/cmdline.txt || sed -i 's/rootwait/rootwait modules-load=dwc2/' $BOOT/cmdline.txt

echo "== 4/8 Memoria USB del coche ($IMG)"
mkdir -p $IMG_DIR
if [ ! -f $IMG ]; then
  if [ -z "$SIZE" ]; then
    FREE=$(df --output=avail -B1 / | tail -1)
    SIZE=$(( FREE * 75 / 100 / 1048576 ))M
  fi
  fallocate -l "$SIZE" $IMG
  echo 'start=2048, type=c' | sfdisk -q $IMG
  LOOP=$(losetup -f --show -o 1048576 $IMG)
  mkfs.vfat -F 32 -n TESLACAM $LOOP > /dev/null
  mkdir -p /mnt/tc-init && mount $LOOP /mnt/tc-init && mkdir -p /mnt/tc-init/TeslaCam && umount /mnt/tc-init
  losetup -d $LOOP
  echo "   creada: $SIZE"
else
  echo "   ya existía, se conserva"
fi

echo "== 5/8 Programa y configuración"
mkdir -p $DEST $ETC /var/lib/sentryeye-box
cp "$HERE"/sentryeye_box.py "$HERE"/portal.py "$HERE"/usb-gadget.sh "$HERE"/wifi.sh "$HERE"/menu.sh "$HERE"/setup.sh $DEST/
[ -f "$HERE"/LEEME.md ] && cp "$HERE"/LEEME.md $DEST/
chmod +x $DEST/*.sh
ln -sf $DEST/menu.sh /usr/local/bin/sentryeye
if [ ! -f $ETC/config.json ]; then
  python3 - "$SERVER" "$TOKEN" "$IMG" "$SSID" "$APPASS" "$APN" > $ETC/config.json <<'PY'
import json, sys
server, token, img, ssid, appass, apn = sys.argv[1:7]
print(json.dumps({"server": server, "token": token, "image": img, "offset": 1048576, "mnt": "/mnt/teslacam",
                  "work": "/var/lib/sentryeye-box", "max_work_gb": 8, "auto_update": True,
                  "wifi_mode": "auto", "ap_ssid": ssid, "ap_password": appass, "portal_password": appass,
                  "wifi_networks": [], "apn": apn, "apn_user": "", "apn_password": "", "sim_pin": "",
                  "upload_via": "any", "telegram": {"token": "", "chat": "", "mode": "fallback"}, "videos": {}},
                 indent=1))
PY
  echo "   configuración nueva: $ETC/config.json"
else
  echo "   configuración existente conservada"
  [ -n "$SERVER" ] && python3 $DEST/portal.py set server "$SERVER"
  [ -n "$TOKEN" ] && python3 $DEST/portal.py set token "$TOKEN"
fi
chmod 600 $ETC/config.json

echo "== 6/8 Servicios"
cp "$HERE"/sentryeye-usb.service "$HERE"/sentryeye-box.service "$HERE"/sentryeye-portal.service \
   "$HERE"/sentryeye-wifi.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable sentryeye-usb.service sentryeye-box.service sentryeye-portal.service \
   sentryeye-wifi.service > /dev/null
systemctl restart sentryeye-portal.service || true

echo "== 7/8 Datos móviles"
if [ -n "$APN" ]; then
  python3 $DEST/portal.py apn "$APN"
  echo "   conexión 4G/5G creada con APN $APN"
else
  echo "   módem HiLink: no hace falta nada (aparece como red por cable). Si no es HiLink, pon el APN en el menú."
fi

echo "== 8/8 Wifi propia de la Box Car (se activa al reiniciar)"
# solo se crea: activarla ahora cortaría esta conexión SSH. Al reiniciar, wlan0 pasa a ser la wifi de la Box Car.
bash $DEST/wifi.sh create > /dev/null 2>&1 || true

if [ -n "$SERVER" ] && [ -n "$TOKEN" ]; then
  echo
  echo "Comprobando el servidor..."
  python3 $DEST/portal.py server "$SERVER" "$TOKEN" || echo "   (puedes corregirlo después en el menú o en http://192.168.50.1)"
fi

cat <<TXT

Listo. Reinicia la Pi (sudo reboot) y conéctala al USB de la guantera del coche.

Al arrancar, la Box Car crea su propia wifi:
   Red:        $SSID
   Contraseña: $APPASS
   Página:     http://192.168.50.1   (usuario: caja · contraseña: $APPASS)
   Menú:       ssh $(logname 2>/dev/null || echo pi)@192.168.50.1  y después  sudo sentryeye

En el coche: Ajustes -> Seguridad -> Dashcam y Centinela activados (punto rojo en el icono de la cámara).
TXT
