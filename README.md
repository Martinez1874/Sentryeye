<p align="center">
  <img src="docs/img/logo.png" width="120" alt="SentryEye">
</p>

<h1 align="center">SentryEye 1.0</h1>

<p align="center">
  <b>Tu propio servidor de monitorización y avisos para Tesla.</b><br>
  Recibe la telemetría oficial del coche, guarda el diario y te avisa al instante por la app, Telegram, WhatsApp y llamada.
</p>

<p align="center">
  <img src="docs/img/coche.webp" width="640" alt="Tesla Model S">
</p>

<p align="center">
  🌐 <a href="https://martinez1874.github.io/Sentryeye/"><b>Página de SentryEye</b></a> · 📦 <a href="descargas">Carpeta de descargas</a> · 💬 <a href="https://web.telegram.org/k/#-5689185342">Grupo de Telegram</a>
</p>

---

## ⬇️ Descargas

| | Descarga | Qué es |
|:-:|---|---|
| **1** | 📘 **[Manual (PDF)](https://github.com/Martinez1874/Sentryeye/raw/main/descargas/SentryEye-1.0-Manual.pdf)** | Instalación paso a paso con capturas: servidor, router, Tesla, app, avisos y Box Car. 35 páginas. |
| **2** | 🖥️ **[Servidor](https://github.com/Martinez1874/Sentryeye/raw/main/descargas/SentryEye-servidor-1.0.zip)** | Docker para Synology (Container Manager) y Raspberry Pi. Incluye la carpeta `data` y el asistente de instalación. |
| **3** | 🚗 **[Raspberry Pi Box Car SentryEye](https://github.com/Martinez1874/Sentryeye/raw/main/descargas/Raspberry-Pi-Box-Car-SentryEye-1.0.zip)** | La Raspberry Pi del coche: memoria USB de la dashcam y el Centinela, y envío de vídeos por 4G/5G o wifi. |
| **4** | 📱 **[App de Android (APK)](https://github.com/Martinez1874/Sentryeye/raw/main/descargas/SentryEye-1.0.apk)** | Estado del coche y avisos al instante, también con la app cerrada. Android 8 o superior. |

---

## 💬 Comunidad

¿Quieres aportar ideas, mejoras, pruebas o resolver dudas? Únete al **[grupo de Telegram de SentryEye](https://web.telegram.org/k/#-5689185342)**. Todos los que quieran aportar son bienvenidos.

---

## ✨ Qué hace

- 📡 **Telemetría oficial de Tesla** (Fleet Telemetry): km, batería, autonomía, carga, temperaturas, posición, puertas, cerraduras y Centinela.
- 🔔 **Avisos** por la app de Android, Telegram, WhatsApp y llamada de WhatsApp. Eliges el canal de cada aviso.
- 🗺️ **Diario**: viajes, cargas, batería, consumo aparcado, lugares, estadísticas y software.
- 🎥 **Cámaras**: con la Box Car, los vídeos del Centinela y la dashcam llegan al servidor, a Telegram o a WhatsApp.
- 🔌 **Un solo puerto (6333)** para todo. En casa funciona incluso sin Internet.
- ✨ **Instalación guiada**: la primera vez, un asistente pide la contraseña y tu dirección, comprueba el router y lo prepara todo.

> **Solo lectura.** SentryEye no envía ninguna orden al coche: no abre, no cierra, no toca el clima ni la carga y no lo despierta. En Tesla solo pide *Vehicle Information* y *Vehicle Location*.

<p align="center"><img src="docs/img/esquema.png" width="820" alt="Cómo funciona SentryEye"></p>

---

## 📸 Así se ve

**Panel web del servidor**

<p align="center">
  <img src="docs/img/panel-pantalla.jpg" width="820" alt="Panel: Pantalla"><br><br>
  <img src="docs/img/panel-carga.jpg" width="405" alt="Panel: Carga">
  <img src="docs/img/panel-diario.jpg" width="405" alt="Panel: Diario">
</p>

**App de Android**

<p align="center">
  <img src="docs/img/app-bienvenida.jpg" width="160" alt="Bienvenida">
  <img src="docs/img/app-inicio.jpg" width="160" alt="Inicio">
  <img src="docs/img/app-alertas.jpg" width="160" alt="Alertas">
  <img src="docs/img/app-alarma.jpg" width="160" alt="Alarma">
  <img src="docs/img/app-ajustes.jpg" width="160" alt="Ajustes">
</p>

**Raspberry Pi Box Car SentryEye**

<p align="center">
  <img src="docs/img/box-estado.jpg" width="200" alt="Box Car: estado">
  <img src="docs/img/box-modem.jpg" width="200" alt="Box Car: pen USB">
  <img src="docs/img/box-menu.jpg" width="420" alt="Box Car: menú por SSH">
</p>

<sub>Las pantallas de la app son recreaciones a partir de su código. Las del panel y la Box Car son capturas reales con datos de ejemplo.</sub>

---

## 🚀 Instalar en 5 pasos

1. **Servidor.** Synology: sube el zip a `/docker`, descomprímelo y crea el proyecto en Container Manager. Raspberry Pi: `sudo bash instalar-raspberry.sh`.
2. **Abre `http://IP-DEL-SERVIDOR:6333`.** El asistente pide la contraseña y tu dirección, comprueba el puerto 6333 del router y prepara todo.
3. **Tesla.** En el panel, menú Servidor: crea tu aplicación en developer.tesla.com, empareja la llave virtual y activa la telemetría.
4. **App.** Instala el APK y pulsa «Vincular la app SentryEye» desde el panel en el móvil.
5. **Box Car (opcional).** Ejecuta en la Raspberry Pi del coche el script que te da el asistente y conéctala al USB de la guantera.

Todo explicado con imágenes en el **[manual](https://github.com/Martinez1874/Sentryeye/raw/main/descargas/SentryEye-1.0-Manual.pdf)**.

---

## 📂 Código fuente

| Carpeta | Contenido |
|---|---|
| [`servidor/`](servidor) | Servidor SentryEye (Python + receptor oficial de Tesla en Docker). Instrucciones en [`servidor/INSTALAR.md`](servidor/INSTALAR.md). |
| [`box-car-sentryeye/`](box-car-sentryeye) | Raspberry Pi Box Car SentryEye. Instrucciones en [`box-car-sentryeye/LEEME.md`](box-car-sentryeye/LEEME.md). |
| [`app-android/`](app-android) | App de Android (Kotlin + Jetpack Compose). |
| [`docs/`](docs) | Esta página web (GitHub Pages). |

<sub>SentryEye es un proyecto independiente, sin relación con Tesla, Inc.</sub>
