import math
import subprocess
import wave
from functools import lru_cache

from .media import MediaError

WIDTH, HEIGHT = 720, 1280
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans"
PALETTES = (
    ("#0a142e", "#224686", "#8fd7ff"),
    ("#100f29", "#3e3677", "#d7bfff"),
    ("#071c23", "#16646b", "#9af9d9"),
    ("#23132a", "#753d68", "#ffd099"),
)


@lru_cache(maxsize=1)
def narrator(model_path):
    from piper import PiperVoice

    return PiperVoice.load(model_path)


def wrapped_text(draw, text, font, width):
    lines, current = [], ""
    for word in text.split():
        proposed = f"{current} {word}".strip()
        if current and draw.textlength(proposed, font=font) > width:
            lines.append(current)
            current = word
        else:
            current = proposed
    if current:
        lines.append(current)
    return "\n".join(lines)


def draw_card(story, caption, index, total, target):
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    dark, color, accent = PALETTES[index % len(PALETTES)]
    gradient = Image.linear_gradient("L").resize((WIDTH, HEIGHT))
    image = ImageOps.colorize(gradient, dark, color)
    drawing = ImageDraw.Draw(image, "RGBA")
    title_font = ImageFont.truetype(FONT_PATH + "-Bold.ttf", 53)
    caption_font = ImageFont.truetype(FONT_PATH + ".ttf", 39)
    credit_font = ImageFont.truetype(FONT_PATH + ".ttf", 20)
    drawing.rounded_rectangle((32, 34, 688, 1246), radius=36, outline=(234, 247, 255, 64), width=2)
    drawing.multiline_text((64, 118), wrapped_text(drawing, story.title, title_font, 592),
                           font=title_font, fill="#f2f7ff", spacing=9)
    for ring in range(5):
        radius = 100 + ring * 28
        offset = 22 + 19 * (index % 4)
        drawing.arc((360 - radius, 515 - radius, 360 + radius, 515 + radius),
                    18 + offset + 24 * ring, 300 + offset, fill=accent, width=2)
    points = [(360, 386), (467, 512), (360, 650), (249, 512)]
    drawing.polygon(points, fill=(250, 250, 255, 23), outline=accent, width=3)
    drawing.ellipse((335, 488, 385, 538), fill=accent)
    drawing.rounded_rectangle((55, 802, 665, 1115), radius=22,
                              fill=(5, 13, 33, 216), outline=(230, 244, 255, 63), width=2)
    text = wrapped_text(drawing, caption, caption_font, 540)
    box = drawing.multiline_textbbox((0, 0), text, font=caption_font, spacing=10)
    drawing.multiline_text((90, 958 - (box[3] + box[1]) / 2), text, font=caption_font,
                           fill="#f2f7ff", spacing=10)
    drawing.rounded_rectangle((64, 1160, 656, 1167), radius=3, fill=(238, 249, 255, 80))
    drawing.rounded_rectangle((64, 1160, 64 + 592 * (index + 1) / total, 1167),
                              radius=3, fill=accent)
    if story.source:
        drawing.text((64, 1183), "Texto adaptado de Wikipedia · CC BY-SA 4.0",
                     font=credit_font, fill="#dceafd")
        credit = story.source.removeprefix("https://")
    else:
        credit = "Relato de ClipFlow"
    drawing.text((64, 1207), credit, font=credit_font, fill="#dceafd")
    image.save(target, quality=91)


def generate_story_video(story, folder, target, model_path, threads):
    voice = narrator(model_path)
    audio = folder / "narration.wav"
    sequence = folder / "scenes.ffconcat"
    manifest = ["ffconcat version 1.0\n"]
    total_duration = 0
    with wave.open(str(audio), "wb") as whole:
        for index, line in enumerate(story.lines):
            scene = folder / f"scene-{index}.jpg"
            speech = folder / "speech.wav"
            draw_card(story, line, index, len(story.lines), scene)
            with wave.open(str(speech), "wb") as wav_file:
                voice.synthesize_wav(line, wav_file)
            with wave.open(str(speech), "rb") as part:
                rate = part.getframerate()
                if index == 0:
                    whole.setparams(part.getparams())
                frames = part.getnframes()
                whole.writeframes(part.readframes(frames))
            silence = round(rate * .18)
            whole.writeframes(b"\0\0" * silence)
            length = (frames + silence) / rate
            total_duration += length
            manifest.extend([f"file {scene.name}\n", f"duration {length:.6f}\n"])

    manifest.append(f"file {scene.name}\n")
    sequence.write_text("".join(manifest), encoding="utf-8")
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-filter_threads", str(threads),
        "-protocol_whitelist", "file", "-f", "concat", "-safe", "1", "-i", str(sequence),
        "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-vf", "fps=24,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-threads", str(threads),
        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-shortest",
        "-metadata", f"title={story.title}",
    ]
    if story.source:
        cmd.extend(["-metadata", f"comment=Texto adaptado de {story.source} · CC BY-SA 4.0"])
    try:
        subprocess.run([*cmd, str(target)], capture_output=True, check=True, timeout=115)
    except subprocess.SubprocessError:
        raise MediaError("No se pudo ensamblar el video narrado.") from None
    return math.ceil(total_duration)
