import re
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, Field


class SourceRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


YOUTUBE_VIDEO_ID = r"[A-Za-z0-9_-]{11}"


def youtube(path, query):
    if path.rstrip("/") == "/watch":
        return parse_qs(query).get("v", [""])[0]
    return (match(rf"/(?:live/|shorts/|embed/)?({YOUTUBE_VIDEO_ID})", path)
            or match(r"/(@[\w.-]{2,64})(?:/live)?", path)
            or match(r"/channel/(UC[\w-]{22})(?:/live)?", path))


def match(pattern, path):
    result = re.fullmatch(pattern, path.rstrip("/"), re.ASCII)
    return result[1] if result else None


def facebook(path, query):
    if path in ("/watch", "/watch/", "/video.php"):
        return parse_qs(query).get("v", [""])[0]
    return match(r"/(?:(?:[\w.-]+/)?videos/|reel/|live/|share/v/|share/r/|)([\w.-]{2,80})", path)


CONNECTORS = (
    ("YouTube", {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}, youtube),
    ("Twitch", {"twitch.tv", "www.twitch.tv", "m.twitch.tv", "clips.twitch.tv"},
     lambda path, _: match(r"/(?:videos/|[\w-]+/clip/)?([\w-]{1,100})", path)),
    ("Kick", {"kick.com", "www.kick.com"},
     lambda path, _: match(r"/(?:video/)?([\w-]{1,80})(?:/videos)?", path)),
    ("TikTok Live", {"tiktok.com", "www.tiktok.com", "m.tiktok.com"},
     lambda path, _: match(r"/@([\w.-]{2,64})(?:/live|/video/\d+)?", path)),
    ("Facebook", {"facebook.com", "www.facebook.com", "m.facebook.com", "fb.watch"}, facebook),
)


def identify(url):
    url = url.strip()
    if any(ord(char) <= 32 or ord(char) == 127 for char in url) or "\\" in url:
        raise ValueError("Introduce una URL HTTPS válida.")
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None, 443)):
            raise ValueError
    except ValueError:
        raise ValueError("Introduce una URL HTTPS válida, sin credenciales ni puertos personalizados.") from None

    for platform, hosts, resolve in CONNECTORS:
        if parsed.hostname in hosts:
            identifier = resolve(parsed.path, parsed.query)
            pattern = r"[\w.-]{1,100}"
            if platform == "YouTube":
                pattern = YOUTUBE_VIDEO_ID
                if parsed.path.rstrip("/") != "/watch":
                    pattern = rf"(?:{YOUTUBE_VIDEO_ID}|@[\w.-]{{2,64}}|UC[\w-]{{22}})"
            if not identifier or not re.fullmatch(pattern, identifier, re.ASCII):
                raise ValueError(f"Introduce un enlace de video o transmisión válido de {platform}.")
            if platform == "YouTube":
                video_id = identifier if re.fullmatch(YOUTUBE_VIDEO_ID, identifier) else None
                return {
                    "platform": platform,
                    "identifier": identifier,
                    "import_available": False,
                    "video_id": video_id,
                    "message": ("Enlace de YouTube identificado."
                                if video_id else "Pega el enlace del video o directo específico para abrir el reproductor."),
                }
            return {
                "platform": platform,
                "identifier": identifier,
                "import_available": False,
                "message": f"Enlace de {platform} identificado. Para procesar este contenido, sube un MP4 que tengas permiso de usar.",
            }

    if parsed.path.lower().endswith(".mp4"):
        return {
            "platform": "Video grabado",
            "import_available": False,
            "message": "Enlace de archivo MP4 identificado. Descarga el archivo desde su origen autorizado y súbelo aquí.",
        }
    raise ValueError("Plataforma desconocida. Usa un enlace compatible o sube un MP4.")
