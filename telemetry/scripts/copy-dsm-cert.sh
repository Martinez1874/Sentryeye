#!/bin/sh
# Copia el certificado Let's Encrypt que DSM gestiona para TU dominio al receptor de telemetría
# y reinicia el contenedor si ha cambiado.
# Ejecutar como root desde DSM → Panel de control → Programador de tareas (diario).
#   sh /volume1/docker/centryalert-telemetry/scripts/copy-dsm-cert.sh josephkarlsen.sytes.net
set -eu

DOMAIN="${1:-josephkarlsen.sytes.net}"
BASE="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$BASE/certs"
ARCHIVE=/usr/syno/etc/certificate/_archive
DOCKER=/usr/local/bin/docker
[ -x "$DOCKER" ] || DOCKER=docker

mkdir -p "$DEST"
chmod 700 "$DEST"

SRC=""
for dir in "$ARCHIVE"/*/; do
  [ -f "$dir/cert.pem" ] || continue
  if openssl x509 -in "$dir/cert.pem" -noout -text 2>/dev/null | grep -q "DNS:$DOMAIN"; then
    SRC="$dir"
    break
  fi
done

if [ -z "$SRC" ]; then
  echo "ERROR: no encuentro en DSM un certificado para $DOMAIN."
  echo "Créalo en Panel de control → Seguridad → Certificado → Añadir → Let's Encrypt."
  exit 1
fi

changed=0
for f in fullchain.pem privkey.pem chain.pem; do
  if ! cmp -s "$SRC/$f" "$DEST/$f" 2>/dev/null; then
    cp "$SRC/$f" "$DEST/$f"
    changed=1
  fi
done
chmod 600 "$DEST/privkey.pem"
chmod 644 "$DEST/fullchain.pem" "$DEST/chain.pem"

# CA que se envía al coche: intermedio de Let's Encrypt + raíces ISRG.
if [ ! -f "$DEST/isrg-roots.pem" ]; then
  { curl -fsS https://letsencrypt.org/certs/isrgrootx1.pem; echo; curl -fsS https://letsencrypt.org/certs/isrg-root-x2.pem; } > "$DEST/isrg-roots.pem"
fi
cat "$DEST/chain.pem" "$DEST/isrg-roots.pem" > "$DEST/ca.pem.new"
if ! cmp -s "$DEST/ca.pem.new" "$DEST/ca.pem" 2>/dev/null; then
  mv "$DEST/ca.pem.new" "$DEST/ca.pem"
  changed=1
else
  rm -f "$DEST/ca.pem.new"
fi
chmod 644 "$DEST/ca.pem"

echo "Certificado de $DOMAIN tomado de $SRC"
openssl x509 -in "$DEST/fullchain.pem" -noout -enddate

if [ "$changed" = 1 ]; then
  echo "Certificado actualizado: reiniciando el receptor…"
  $DOCKER restart centryalert-fleet-telemetry >/dev/null 2>&1 || echo "(el contenedor aún no existe; arrancará con el certificado nuevo)"
else
  echo "Sin cambios."
fi
