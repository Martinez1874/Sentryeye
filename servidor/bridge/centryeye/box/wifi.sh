#!/bin/bash
# Raspberry Pi Box Car SentryEye · wifi de la Box Car (NetworkManager)
#
# Modos (se eligen en http://192.168.50.1 o con «sudo sentryeye»):
#   ap      -> siempre su propia wifi (SentryEye-XXXX, http://192.168.50.1). Envía por el módem 4G/5G.
#   auto    -> su propia wifi; cuando nadie está conectado a ella, cada 10 min prueba las wifis guardadas
#              (casa, garaje, móvil…). Si conecta, envía por ahí; si la pierde, vuelve a su wifi propia.
#   client  -> siempre conectada a una de las wifis guardadas; si no hay ninguna, su wifi propia (reintenta cada 5 min).
#
#   wifi.sh watch   servicio: aplica el modo al arrancar y vigila la conexión
#   wifi.sh ap      activar ya la wifi propia
#   wifi.sh client  conectar ya a una wifi guardada (si falla, vuelve la propia)
#   wifi.sh apply   volver a crear la wifi propia con su nombre y contraseña
#   wifi.sh create  solo crearla, sin activarla (instalación por SSH)
#   wifi.sh scan    redes wifi visibles
CONF=/etc/sentryeye-box/config.json
AP=sl-ap

get() { python3 -c "import json;c=json.load(open('$CONF'));v=c.get('$1');print('' if v is None else v)" 2>/dev/null; }

# wifis guardadas: «ssid<TAB>contraseña» por línea (también la antigua «wifi de casa»)
nets() {
  python3 - "$CONF" <<'PY' 2>/dev/null
import json, sys
c = json.load(open(sys.argv[1]))
nets = [n for n in (c.get("wifi_networks") or []) if n.get("ssid")]
if not nets and c.get("home_ssid"):
    nets = [{"ssid": c["home_ssid"], "password": c.get("home_password") or ""}]
for n in nets[:3]:
    print("%s\t%s" % (n["ssid"].replace("\t", " "), n.get("password") or ""))
PY
}

ensure_ap() {
  local ssid pass
  ssid="$(get ap_ssid)"; pass="$(get ap_password)"
  [ -n "$ssid" ] || ssid="SentryEye-Box"
  [ ${#pass} -ge 8 ] || pass="sentryeye"
  nmcli connection delete "$AP" >/dev/null 2>&1
  nmcli connection add type wifi ifname wlan0 con-name "$AP" autoconnect yes ssid "$ssid" \
    802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.channel 6 \
    ipv4.method shared ipv4.addresses 192.168.50.1/24 ipv6.method disabled \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$pass" connection.autoconnect-priority 100 >/dev/null
}

ap_active() { nmcli -t -f NAME connection show --active 2>/dev/null | grep -qx "$AP"; }
client_active() { nmcli -t -f NAME connection show --active 2>/dev/null | grep -q "^sl-net-"; }
ap_clients() { iw dev wlan0 station dump 2>/dev/null | grep -c "^Station"; }

ap() {
  rfkill unblock wifi 2>/dev/null
  nmcli connection show "$AP" >/dev/null 2>&1 || ensure_ap
  nmcli connection modify "$AP" connection.autoconnect yes
  nmcli connection up "$AP" >/dev/null 2>&1 && echo "Wifi propia activa: $(get ap_ssid) · http://192.168.50.1"
}

client() {
  local i=0 ssid pass ok=1
  rfkill unblock wifi 2>/dev/null
  if [ -z "$(nets)" ]; then echo "No hay wifis guardadas para enviar"; ap_active || ap; return 1; fi
  nmcli connection modify "$AP" connection.autoconnect no 2>/dev/null
  nmcli connection down "$AP" >/dev/null 2>&1
  while IFS=$'\t' read -r ssid pass; do
    i=$((i + 1))
    nmcli connection delete "sl-net-$i" >/dev/null 2>&1
    if [ -n "$pass" ]; then
      nmcli connection add type wifi ifname wlan0 con-name "sl-net-$i" autoconnect no ssid "$ssid" \
        wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$pass" >/dev/null
    else
      nmcli connection add type wifi ifname wlan0 con-name "sl-net-$i" autoconnect no ssid "$ssid" >/dev/null
    fi
    if timeout 45 nmcli --wait 40 connection up "sl-net-$i" >/dev/null 2>&1; then
      echo "Conectada a la wifi «$ssid»"; ok=0; break
    fi
  done <<< "$(nets)"
  if [ $ok -ne 0 ]; then echo "No se pudo conectar a ninguna wifi guardada: vuelve la wifi propia"; ap; fi
  return $ok
}

watch() {
  sleep 5
  local mode last=0 now every
  mode="$(get wifi_mode)"
  if [ "$mode" = "client" ] || [ "$mode" = "auto" ] || [ "$mode" = "home" ]; then client || true; else ap; fi
  last=$(date +%s)
  while true; do
    sleep 60
    mode="$(get wifi_mode)"; [ "$mode" = "home" ] && mode=client
    if [ "$mode" != "client" ] && [ "$mode" != "auto" ]; then
      client_active && nmcli connection down "$(nmcli -t -f NAME connection show --active | grep '^sl-net-' | head -1)" >/dev/null 2>&1
      ap_active || ap
      continue
    fi
    client_active && continue                      # enviando por una wifi guardada: todo bien
    [ "$mode" = "client" ] && every=300 || every=600
    now=$(date +%s)
    if ap_active && [ "$(ap_clients)" -gt 0 ]; then continue; fi   # alguien está configurando la Box Car: no se corta
    if [ $((now - last)) -ge $every ] && [ -n "$(nets)" ]; then
      last=$now
      client >/dev/null || true
    elif ! ap_active; then
      ap >/dev/null
    fi
  done
}

case "$1" in
  ap) ap;;
  client|home) client;;
  apply) ensure_ap; ap_active && nmcli connection up "$AP" >/dev/null 2>&1; [ "$(get wifi_mode)" = "ap" ] && ap; true;;
  create) ensure_ap; nmcli connection modify "$AP" connection.autoconnect no;;
  scan) nmcli -t -f SSID,SIGNAL,SECURITY device wifi list --rescan yes 2>/dev/null | awk -F: '$1!=""' | sort -t: -k2 -nr | awk -F: '!seen[$1]++';;
  watch) watch;;
  boot) watch;;
  *) echo "Uso: wifi.sh watch|ap|client|apply|create|scan"; exit 1;;
esac
