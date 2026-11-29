#!/bin/bash
# SentryEye · instalación del SERVIDOR en una Raspberry Pi desde cero
# (Raspberry Pi 4 o 5 con Raspberry Pi OS 64 bits; también vale cualquier Debian/Ubuntu de 64 bits).
#
#   sudo bash instalar-raspberry.sh                 (instalación limpia: lo demás se hace en el asistente del navegador)
#   Opciones: [--videos /mnt/disco/grabaciones] [--port 6333]
#             [--domain midominio.sytes.net --letsencrypt correo@ejemplo.com]   (certificado de Let's Encrypt)
#
# Instala Docker, deja el servidor en /opt/sentryeye y lo arranca. Después abre http://IP-DE-LA-PI:6333
# desde tu red: una ventana te pide la contraseña, tu dirección, comprueba el router y lo deja todo configurado.
set -e
DOMAIN=""; PORT="6333"; TELE=""; LE_MAIL=""; VIDEOS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN="$2"; shift 2;;
    --port) PORT="$2"; shift 2;;
    --telemetry-host) TELE="$2"; shift 2;;
    --letsencrypt) LE_MAIL="$2"; shift 2;;
    --videos) VIDEOS="$2"; shift 2;;
    *) echo "Opción desconocida: $1"; exit 1;;
  esac
done
[ "$(id -u)" = "0" ] || { echo "Ejecuta con sudo: sudo bash instalar-raspberry.sh"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST=/opt/sentryeye

DOMAIN="$(echo "$DOMAIN" | sed -E 's#^https?://##; s#[:/].*$##' | tr 'A-Z' 'a-z')"
if [ -n "$LE_MAIL" ] && [ -z "$DOMAIN" ]; then echo "Para --letsencrypt indica también --domain"; exit 1; fi

echo "== 1/5 Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker >/dev/null
docker compose version >/dev/null 2>&1 || apt-get install -y -qq docker-compose-plugin
timedatectl set-timezone Europe/Madrid 2>/dev/null || true

echo "== 2/5 Programa en $DEST"
mkdir -p $DEST
cp -r "$HERE"/bridge "$HERE"/docker-compose.raspberry.yml $DEST/
[ -f "$HERE"/INSTALAR.md ] && cp "$HERE"/INSTALAR.md $DEST/
mkdir -p $DEST/data/tls
[ -n "$VIDEOS" ] && mkdir -p "$VIDEOS"
cat > $DEST/.env <<ENV
# vacío: la dirección se pone en el asistente del navegador (se guarda en data/settings.json)
PUBLIC_HOSTNAME=
PUBLIC_PORT=$PORT
TELEMETRY_HOSTNAME=$TELE
TZ=Europe/Madrid
GRABACIONES=${VIDEOS:-./grabaciones}
ENV

echo "== 3/5 Certificado HTTPS"
if [ -n "$LE_MAIL" ]; then
  apt-get install -y -qq certbot >/dev/null
  echo "   Let's Encrypt necesita el puerto 80 abierto hacia esta Pi SOLO mientras emite o renueva el certificado."
  certbot certonly --standalone --non-interactive --agree-tos -m "$LE_MAIL" -d "$DOMAIN" \
    --deploy-hook "cp -L /etc/letsencrypt/live/$DOMAIN/fullchain.pem /etc/letsencrypt/live/$DOMAIN/privkey.pem $DEST/data/tls/" \
    && cp -L /etc/letsencrypt/live/$DOMAIN/fullchain.pem /etc/letsencrypt/live/$DOMAIN/privkey.pem $DEST/data/tls/ \
    || echo "   No se pudo emitir (¿puerto 80 cerrado?). Se usa el certificado propio; repite con: sudo certbot certonly --standalone -d $DOMAIN"
else
  echo "   Certificado propio de SentryEye (en casa entras por http://IP:$PORT; desde fuera el navegador avisará la primera vez)."
  echo "   Puedes poner uno tuyo en $DEST/data/tls/fullchain.pem y privkey.pem cuando quieras (se carga solo)."
fi

echo "== 4/5 Arranque (la primera vez construye la imagen: unos minutos)"
cd $DEST
docker compose -f docker-compose.raspberry.yml --env-file .env up -d --build

echo "== 5/5 Comprobación"
for i in $(seq 1 30); do
  if docker exec sentryeye wget -qO- http://127.0.0.1:8787/health >/dev/null 2>&1; then OK=1; break; fi
  sleep 2
done
IP=$(hostname -I | awk '{print $1}')
cat <<TXT

$( [ -n "$OK" ] && echo "SentryEye está en marcha." || echo "Aún arrancando: mira 'docker logs -f sentryeye'." )

  ┌──────────────────────────────────────────────────────────────┐
     Abre ahora en un ordenador o móvil de tu wifi:
        http://$IP:$PORT
     y sigue la ventana de instalación (contraseña, dirección,
     comprobación del router y script de la Raspberry Pi Box Car SentryEye).
  └──────────────────────────────────────────────────────────────┘

  Registro:     docker logs -f sentryeye
  Actualizar:   copia la carpeta bridge nueva a $DEST y ejecuta:
                cd $DEST && docker compose -f docker-compose.raspberry.yml --env-file .env up -d --build
TXT
