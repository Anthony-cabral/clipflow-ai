import json
import math
import subprocess
from dataclasses import dataclass


class MediaError(ValueError):
    pass


@dataclass(frozen=True)
class VideoInfo:
    duration: float
    index: int
    audio_index: int | None


def media_input(path, threads):
    return ["-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0",
            "-threads", str(threads), "-i", str(path)]


def inspect_video(path, max_duration, max_pixels):
    try:
        # Force the MP4 demuxer and keep container references disabled.
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
             "-enable_drefs", "0", "-show_format", "-show_streams", "-of", "json", str(path)],
            capture_output=True, check=True, timeout=30,
        )
        probe = json.loads(result.stdout)
        duration = float(probe["format"]["duration"])
        video = next(stream for stream in probe["streams"]
                     if stream["codec_type"] == "video" and not stream["disposition"]["attached_pic"])
        width, height = video["width"], video["height"]
    except (subprocess.SubprocessError, ValueError, KeyError, StopIteration):
        raise MediaError("No se encontró una pista de video MP4 válida.") from None
    if not math.isfinite(duration) or not 0 < duration <= max_duration:
        raise MediaError(f"El video debe durar como máximo {max_duration} segundos.")
    if not (2 <= width <= 4096 and 2 <= height <= 4096 and width * height <= max_pixels):
        raise MediaError("La resolución del archivo supera el límite admitido.")
    audio = next((stream["index"] for stream in probe["streams"] if stream["codec_type"] == "audio"), None)
    return VideoInfo(duration, video["index"], audio)


def dimensions(aspect, resolution):
    long_side = round((resolution * 16 / 9) / 2) * 2
    return {"9:16": (resolution, long_side), "16:9": (long_side, resolution), "1:1": (resolution, resolution)}[aspect]


def render_clip(source, target, *, video, start, duration, aspect, resolution, template, threads):
    if start + duration > video.duration + 0.05:
        raise MediaError("El video no tiene suficiente duración desde ese punto. Ajusta el inicio o la duración.")

    index = video.index
    width, height = dimensions(aspect, resolution)
    size = f"{width}:{height}"
    if template == "center":
        graph = (f"[0:{index}]scale={size}:force_original_aspect_ratio=increase:force_divisible_by=2,"
                 f"crop={size},setsar=1[v]")
    else:
        graph = (
            f"[0:{index}]split[bg][fg];"
            f"[bg]scale={size}:force_original_aspect_ratio=increase:force_divisible_by=2,"
            f"crop={size},boxblur=18:2[blur];"
            f"[fg]scale={size}:force_original_aspect_ratio=decrease:force_divisible_by=2[front];"
            "[blur][front]overlay=(W-w)/2:(H-h)/2,setsar=1[v]"
        )
    try:
        subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-filter_complex_threads", str(threads),
             "-ss", str(start), *media_input(source, threads), "-t", str(duration),
             "-filter_complex", graph, "-map", "[v]", "-map", "0:a:0?",
             "-map_metadata", "-1", "-map_chapters", "-1", "-r", "30", "-pix_fmt", "yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-threads", str(threads),
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target)],
            capture_output=True, check=True, timeout=380,
        )
    except subprocess.TimeoutExpired:
        raise MediaError("El renderizado excedió el tiempo disponible.") from None
    except subprocess.CalledProcessError:
        raise MediaError("FFmpeg no pudo convertir el video. Comprueba el archivo e inténtalo de nuevo.") from None
