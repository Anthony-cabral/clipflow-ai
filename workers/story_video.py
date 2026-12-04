import logging
import math
import subprocess
import wave
from functools import lru_cache

from .media import MediaError
from .story_art import HEIGHT, WIDTH, StoryArtist

FPS = 24
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def narrator(model_path):
    from piper import PiperVoice

    return PiperVoice.load(model_path)


def narrate(story, folder, voice):
    audio = folder / "narration.wav"
    scene_audio = folder / "speech.wav"
    lengths = []
    with wave.open(str(audio), "wb") as whole:
        for index, line in enumerate(story.lines):
            with wave.open(str(scene_audio), "wb") as wav_file:
                voice.synthesize_wav(line, wav_file)
            with wave.open(str(scene_audio), "rb") as part:
                rate = part.getframerate()
                if index == 0:
                    whole.setparams(part.getparams())
                frames = part.getnframes()
                whole.writeframes(part.readframes(frames))
            silence = round(rate * .18)
            whole.writeframes(b"\0\0" * silence)
            lengths.append((frames + silence) / rate)
    return audio, lengths


def encode_story(story, artist, audio, lengths, target, threads, diagnostics):
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-filter_threads", str(threads),
        "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}",
        "-framerate", str(FPS), "-i", "pipe:0", "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0", "-vf", "scale=720:1280:flags=lanczos,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-threads", str(threads),
        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-shortest",
        "-metadata", f"title={artist.title}",
    ]
    if story.source:
        cmd.extend(["-metadata", f"comment=Texto adaptado de {story.source} · CC BY-SA 4.0"])
    total_duration = sum(lengths)
    frame_number = 0
    scene_start = 0.0
    with diagnostics.open("wb") as errors, subprocess.Popen(
        [*cmd, str(target)], stdin=subprocess.PIPE, stderr=errors,
    ) as encoder:
        try:
            for index, duration in enumerate(lengths):
                last_frame = math.ceil((scene_start + duration) * FPS)
                for frame_number in range(frame_number, last_frame):
                    seconds = frame_number / FPS
                    image = artist.frame(index, seconds - scene_start, duration, seconds, total_duration)
                    encoder.stdin.write(image.tobytes())
                frame_number = last_frame
                scene_start += duration
            encoder.stdin.close()
            if encoder.wait(timeout=120) != 0:
                raise subprocess.CalledProcessError(encoder.returncode, "ffmpeg")
        finally:
            if encoder.poll() is None:
                encoder.kill()


def generate_story_video(story, folder, target, model_path, threads):
    audio, lengths = narrate(story, folder, narrator(model_path))
    artist = StoryArtist(story.title, story.source, story.lines)
    diagnostics = folder / "animation.log"
    try:
        encode_story(story, artist, audio, lengths, target, threads, diagnostics)
    except (BrokenPipeError, subprocess.SubprocessError, OSError):
        if diagnostics.exists():
            logger.error("Story video encoding failed: %s", diagnostics.read_text(errors="replace")[-1500:])
        raise MediaError("No se pudo ensamblar el video animado.") from None
    return math.ceil(sum(lengths))
