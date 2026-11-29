#!/bin/bash
# Raspberry Pi Box Car SentryEye · menú interno (sudo sentryeye) — lo mismo que la página http://192.168.50.1
DIR=/opt/sentryeye-box
P="python3 $DIR/portal.py"
[ "$(id -u)" = "0" ] || exec sudo "$0" "$@"
command -v whiptail >/dev/null || { echo "Falta whiptail: sudo apt install whiptail"; exit 1; }
T="Raspberry Pi Box Car SentryEye"

msg() { whiptail --title "$T" --scrolltext --msgbox "$1" 22 76; }
ask() { whiptail --title "$T" --inputbox "$1" 10 72 "$2" 3>&1 1>&2 2>&3; }
askpw() { whiptail --title "$T" --passwordbox "$1" 10 72 3>&1 1>&2 2>&3; }
yes_no() { whiptail --title "$T" --yesno "$1" 10 70; }

menu_envio() {
  while true; do
    C=$(whiptail --title "$T" --menu "Dónde enviar los vídeos y avisos" 18 76 6 \
      1 "Servidor SentryEye (dirección y token)" \
      2 "Probar la conexión con el servidor" \
      3 "Telegram directo desde la Box Car" \
      4 "Por qué red enviar (cualquiera / solo wifi)" 3>&1 1>&2 2>&3) || return
    case "$C" in
      1) U=$(ask "Dirección del servidor (https://tu-dominio:6333)" "$($P get server)") || continue
         K=$(askpw "Token de la Box Car (panel del servidor → Cámaras → Configuración → Raspberry Pi Box Car SentryEye). Vacío = el guardado") || continue
         [ -n "$K" ] || K="$($P get token)"
         msg "$($P server "$U" "$K" 2>&1)";;
      2) U="$($P get server)"; K="$($P get token)"
         if [ -z "$U" ]; then msg "Aún no hay servidor configurado."; else msg "$($P server "$U" "$K" 2>&1)"; fi;;
      3) M=$(whiptail --title "$T" --menu "Telegram directo desde la Box Car" 14 76 3 \
           off "No usar" fallback "Solo si el servidor no responde (2 min)" \
           always "Siempre (aviso y vídeo al momento, además del servidor)" 3>&1 1>&2 2>&3) || continue
         if [ "$M" = "off" ]; then $P setjson telegram '{"token":"","chat":"","mode":"off"}'
         else
           TK=$(askpw "Token del bot de Telegram (de @BotFather)") || continue
           CH=$(ask "Chat id (varios separados por comas)" "") || continue
           $P setjson telegram "$(python3 -c 'import json,sys;print(json.dumps({"token":sys.argv[1],"chat":sys.argv[2],"mode":sys.argv[3]}))' "$TK" "$CH" "$M")"
         fi
         systemctl restart sentryeye-box; msg "Telegram directo: $M";;
      4) V=$(whiptail --title "$T" --menu "Enviar los vídeos al servidor por" 12 76 2 \
           any "Cualquiera: pen USB 4G/5G o wifi" wifi "Solo wifi (ahorra datos: espera a una wifi guardada)" 3>&1 1>&2 2>&3) || continue
         $P set upload_via "$V"; systemctl restart sentryeye-box; msg "Red para enviar: $V";;
    esac
  done
}

menu_modem() {
  while true; do
    C=$(whiptail --title "$T" --menu "Pen USB 4G/5G (datos móviles)" 16 76 4 \
      1 "Estado del pen USB (operador, señal)" \
      2 "Pen HiLink (funciona solo, sin APN)" \
      3 "Módem con APN (APN, usuario, contraseña, PIN de la SIM)" 3>&1 1>&2 2>&3) || return
    case "$C" in
      1) msg "$($P modem 2>&1)";;
      2) msg "$($P apn "" 2>&1; echo 'Pen HiLink: sin APN.')";;
      3) A=$(ask "APN de tu operador" "$($P get apn)") || continue
         U=$(ask "Usuario del APN (casi siempre vacío)" "$($P get apn_user)") || continue
         W=$(askpw "Contraseña del APN (vacío = la guardada o ninguna)") || continue
         N=$(askpw "PIN de la SIM (vacío = el guardado o sin PIN)") || continue
         msg "$($P apn "$A" "$U" "$W" "$N" 2>&1; echo; $P modem 2>&1)";;
    esac
  done
}

menu_wifi() {
  while true; do
    C=$(whiptail --title "$T" --menu "Wifi (modo actual: $($P get wifi_mode))" 18 76 6 \
      1 "Modo de la wifi" \
      2 "Wifis guardadas para enviar (casa, garaje, móvil…)" \
      3 "Ver wifis cercanas" \
      4 "Wifi propia de la Box Car (nombre y contraseña)" \
      5 "Conectar ahora a una wifi guardada" \
      6 "Volver ahora a la wifi propia" 3>&1 1>&2 2>&3) || return
    case "$C" in
      1) M=$(whiptail --title "$T" --menu "Modo de la wifi" 14 76 3 \
           auto "Automático: propia y, si nadie conectado, prueba las guardadas cada 10 min" \
           ap "Solo wifi propia (envía por el pen USB 4G/5G)" \
           client "Siempre a una wifi guardada (si no hay ninguna, la propia)" 3>&1 1>&2 2>&3) || continue
         $P set wifi_mode "$M"; systemctl restart sentryeye-wifi; msg "Modo de la wifi: $M";;
      2) ARGS=()
         for i in 1 2 3; do
           S=$(ask "Wifi $i: nombre (vacío = ninguna)" "$($P nets | sed -n "${i}p")") || break
           [ -z "$S" ] && continue
           W=$(askpw "Wifi $i «$S»: contraseña (mínimo 8; vacío si es abierta)") || break
           ARGS+=("$S" "$W")
         done
         if [ ${#ARGS[@]} -eq 0 ]; then $P setjson wifi_networks '[]'; else $P nets "${ARGS[@]}"; fi
         systemctl restart sentryeye-wifi; msg "Wifis guardadas:\n$($P nets)";;
      3) msg "$($P scan 2>&1 | head -30)";;
      4) S=$(ask "Nombre de la wifi propia" "$($P get ap_ssid)") || continue
         W=$(askpw "Contraseña (mínimo 8; vacío = sin cambios)") || continue
         [ -n "$S" ] && $P set ap_ssid "$S"
         if [ -n "$W" ]; then [ ${#W} -ge 8 ] && $P set ap_password "$W" || { msg "Mínimo 8 caracteres."; continue; }; fi
         bash $DIR/wifi.sh create; systemctl restart sentryeye-wifi; msg "Wifi propia: $($P get ap_ssid) · http://192.168.50.1";;
      5) msg "$(bash $DIR/wifi.sh client 2>&1)";;
      6) msg "$(bash $DIR/wifi.sh ap 2>&1)";;
    esac
  done
}

while true; do
  CH=$(whiptail --title "$T" --menu "Menú interno de la Raspberry Pi Box Car SentryEye" 22 76 12 \
    1 "Estado de la Box Car" \
    2 "Dónde enviar los vídeos y avisos (servidor, Telegram)" \
    3 "Pen USB 4G/5G (APN, PIN, estado)" \
    4 "Wifi (propia, wifis guardadas para enviar)" \
    5 "Memoria USB del coche (crear con otro tamaño)" \
    6 "Contraseña de la página http://192.168.50.1" \
    7 "Ver registro en directo (Ctrl+C para salir)" \
    8 "Reiniciar el servicio (reenvía lo pendiente)" \
    9 "Actualizar ahora desde el servidor" \
    10 "Reiniciar la Box Car" \
    11 "Apagar la Box Car" 3>&1 1>&2 2>&3) || exit 0
  case "$CH" in
    1) msg "$($P status)";;
    2) menu_envio;;
    3) menu_modem;;
    4) menu_wifi;;
    5) Z=$(ask "Nuevo tamaño de la memoria del coche (p. ej. 64G). Se BORRAN las grabaciones." "") || continue
       yes_no "¿Borrar todas las grabaciones y crear la memoria de $Z?" && msg "$($P usb-resize "$Z" 2>&1)";;
    6) W=$(askpw "Nueva contraseña de la página (mínimo 8; usuario: caja)") || continue
       if [ ${#W} -ge 8 ]; then $P set portal_password "$W"; msg "Contraseña cambiada."; else msg "Mínimo 8 caracteres."; fi;;
    7) clear; journalctl -u sentryeye-box -u sentryeye-wifi -f;;
    8) systemctl restart sentryeye-box; msg "Servicio reiniciado.";;
    9) msg "$($P update 2>&1)";;
    10) yes_no "¿Reiniciar la Box Car?" && systemctl reboot;;
    11) yes_no "¿Apagar la Box Car?" && systemctl poweroff;;
  esac
done
