# Plataformas y siguiente integración

Los conectores de validación de enlaces extraen un identificador cuando el formato lo permite. Para un video o directo específico de YouTube, ClipFlow muestra el reproductor oficial y permite elegir un tramo inicial y su duración. YouTube controla si el video se puede insertar y si el directo permite retroceder. Para exportar un MP4 se necesita un archivo de origen, que puede cargarse desde Crear clips.

| Plataforma | Capacidades de Fase 1 | Trabajo pendiente |
| --- | --- | --- |
| YouTube y YouTube Live | Identificación del enlace, reproductor integrado y vista de fragmentos por tiempo | Metadatos autorizados, detección automática y flujos para fuentes de video autorizadas |
| Twitch | Identificación de canal, VOD o clip | Helix para metadatos/estado y medios según permisos y endpoint oficial |
| Kick | Identificación de enlace de canal o grabación | API oficial de canales y directos, fuente autorizada cuando exista |
| TikTok Live | Identificación de enlace de perfil o directo compatible | Metadatos y acceso audiovisual si una capacidad oficial aprobada lo permite |
| Facebook Live | Identificación de enlace compatible | Graph API y permisos para páginas y medios administrados |

## Preparación de OAuth y publicación

Estos pasos corresponden a las fases 4 y 5. La Fase 1 funciona con el administrador de la instancia y las credenciales de su bucket.

- **Facebook.** Registrar la app de Meta, configurar Facebook Login, registrar la futura URL HTTPS de callback y solicitar acceso a páginas y publicación de Reels para las cuentas previstas. [Publicación de Facebook Reels](https://developers.facebook.com/docs/video-api/guides/reels-publishing/)
- **Instagram.** Elegir Instagram Login para cuentas Business o Creator, registrar la URL HTTPS de callback y solicitar los permisos de publicación del flujo elegido. Implementar la creación de contenedores y confirmar los estados remotos antes de publicar. [Instagram API con Instagram Login](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/)
- **YouTube.** Crear el proyecto de Google Cloud, habilitar YouTube Data API v3, configurar consentimiento y crear el cliente OAuth de aplicación web con su futura redirección HTTPS. La subida usa `videos.insert` y la privacidad elegida. [YouTube Data API videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert)
