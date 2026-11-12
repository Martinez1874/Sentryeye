# Estado y seguridad

Esta primera entrega es un prototipo compilable de interfaz. No es todavía una app operativa con Tesla.

Tesla documenta el flujo de terceros authorization_code: el usuario inicia sesión en Tesla, concede scopes, Tesla redirige a callback con un code y el servidor intercambia ese code por tokens. El token refresh debe almacenarse de forma segura y el refresh token es rotatorio/de un solo uso, por lo que la nueva respuesta debe persistirse correctamente.

El Client Secret nunca debe incluirse en Android ni en GitHub. Cada usuario debe tener su propio consentimiento y su propio conjunto de tokens. No se deben compartir tokens entre usuarios.

La recepción con pantalla bloqueada requiere implementación y pruebas de notificaciones Android/WorkManager o un servicio de notificaciones push. Los intervalos de trabajo periódico de Android no garantizan entrega instantánea. No utilizar la app como sistema de seguridad crítico.
