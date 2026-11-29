# Manual de SentryAlert

SentryAlert muestra el estado de tu Tesla y te avisa usando tu propio servidor **SentryEye**.

## Vincular
1. Abre SentryEye en el navegador del móvil → **Servidor** → paso **«Vincular la app»**.
2. Pulsa **«Vincular la app nativa»**. La app se abre y se conecta sola.
3. Si prefieres hacerlo a mano: en la app pulsa **«Conectar con SentryEye»** y escribe la dirección del servidor (por ejemplo `https://tu-dominio.com`) y el token de la app que aparece en ese mismo paso.

## Avisos
- **Seguridad:** intrusiones, alarma y Centinela detectados por SentryEye, y cambios de cierre, puertas, maleteros y ubicación.
- **Carga:** inicio, fin o parada de la carga y climatización.
- **Batería baja:** al bajar del porcentaje que elijas en Ajustes.

La app consulta el servidor al abrirla y cada 15 minutos aproximadamente en segundo plano.

## Desconectar
Ajustes → **Servidor SentryEye** → **Desconectar**. Si regeneras el token en SentryEye, vuelve a vincular la app.
