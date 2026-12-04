"""Draw the original illustrations and animate them against the narration clock."""

from dataclasses import dataclass
from functools import lru_cache
from math import cos, pi, sin
from random import Random

WIDTH, HEIGHT = 540, 960
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans"
STYLES = {
    "duel": ("#17152b", "#975141", "#ffc279"),
    "sea": ("#081932", "#146775", "#81e8df"),
    "sky": ("#0a1232", "#304291", "#bcd3ff"),
    "workshop": ("#191736", "#6e3e55", "#ffc59b"),
    "forest": ("#0c2332", "#327467", "#f2e6a4"),
}


def theme_for(title):
    title = title.casefold()
    if "goliat" in title:
        return "duel"
    if any(word in title for word in ("coral", "arrecife", "marino", "océano")):
        return "sea"
    if any(word in title for word in ("telescopio", "antárt", "espacio", "astro")):
        return "sky"
    if any(word in title for word in ("mariposa", "liebre", "tortuga", "semilla", "bosque")):
        return "forest"
    return "workshop"


@lru_cache(maxsize=16)
def font(size, bold=False):
    from PIL import ImageFont

    suffix = "-Bold.ttf" if bold else ".ttf"
    return ImageFont.truetype(FONT_PATH + suffix, size)


def wrapped_text(draw, text, typeface, width):
    lines, current = [], ""
    for word in text.split():
        together = f"{current} {word}".strip()
        if current and draw.textlength(together, font=typeface) > width:
            lines.append(current)
            current = word
        else:
            current = together
    return "\n".join([*lines, current])


@lru_cache(maxsize=len(STYLES))
def sky(theme):
    from PIL import Image, ImageOps

    dark, light, _ = STYLES[theme]
    gradient = Image.linear_gradient("L").resize((WIDTH, HEIGHT))
    return ImageOps.colorize(gradient, dark, light)


PARTICLES = Random(17).sample([(x, y) for x in range(15, 525, 15) for y in range(145, 630, 19)], 46)


def atmosphere(draw, theme, seconds):
    _, _, accent = STYLES[theme]
    for index, (x, y) in enumerate(PARTICLES):
        x = (x + seconds * (12 + index % 8)) % WIDTH
        y += 8 * sin(seconds + index)
        strength = int(45 + 75 * (1 + sin(seconds * 2 + index)) / 2)
        radius = 1 + index % 3 / 2
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(255, 237, 194, strength))
    sun_x = 370 + 11 * sin(seconds * .35)
    for radius, opacity in ((126, 16), (95, 29), (70, 53)):
        draw.ellipse((sun_x - radius, 345 - radius, sun_x + radius, 345 + radius),
                     fill=(255, 192, 130, opacity))
    if theme == "duel":
        draw.ellipse((sun_x - 54, 291, sun_x + 54, 399), fill=accent)


def dunes(draw, seconds):
    for index, (height, color) in enumerate(((548, "#994f4a"), (600, "#643945"), (659, "#402b3c"))):
        speed = (.28 + index * .14) * seconds
        line = [(x, height + sin(x / (94 - 10 * index) + speed) * (27 - index * 4))
                for x in range(0, WIDTH + 11, 10)]
        draw.polygon([*line, (WIDTH, 820), (0, 820)], fill=color)


def warrior(giant, phase):
    from PIL import Image, ImageDraw

    sprite = Image.new("RGBA", (164, 245))
    draw = ImageDraw.Draw(sprite)
    skin = "#ce9b76" if giant else "#eead76"
    clothes = "#3b283d" if giant else "#805348"
    outline = "#231b2d"
    metal = "#bd7957"
    swing = sin(phase)
    draw.line((78, 152, 63 + 3 * swing, 227), fill=outline, width=18)
    draw.line((99, 158, 114 - 5 * swing, 227), fill=outline, width=18)
    draw.rounded_rectangle((48, 220, 74, 235), radius=4, fill=outline)
    draw.rounded_rectangle((105, 220, 133, 235), radius=4, fill=outline)
    draw.polygon([(66, 63), (115, 66), (128, 150), (97, 167), (54, 152)], fill=clothes, outline=outline, width=2)
    draw.polygon([(64, 65), (82, 82), (69, 142), (54, 151)], fill="#ea9b62" if not giant else "#655069")
    draw.line((56, 140, 121, 141), fill=metal if giant else "#ecbd84", width=7)
    draw.ellipse((69, 23, 111, 69), fill=skin, outline=outline, width=2)
    draw.pieslice((61, 15, 116, 66), 170, 354, fill=metal if giant else "#392a39")
    if giant:
        draw.polygon([(70, 23), (89, 2), (106, 21)], fill="#e39b6d")
        draw.line((137, 43, 146, 202), fill="#352539", width=5)
        draw.polygon([(137, 24), (128, 51), (145, 51)], fill="#e5ae88")
        draw.ellipse((4, 101, 73, 181), fill=outline, outline=metal, width=6)
        draw.ellipse((29, 128, 48, 149), fill=metal)
    else:
        arm = (128, 81 - 20 * swing)
        draw.line([(106, 79), (116, 102), arm], fill=skin, width=10)
        draw.line([arm, (154, 59 - 27 * swing)], fill="#f1d7b0", width=2)
        draw.ellipse((149, 54 - 27 * swing, 157, 62 - 27 * swing), fill="#f4dfba")
    return sprite


@lru_cache(maxsize=40)
def posed_warrior(giant, step):
    from PIL import Image

    art = warrior(giant, step * 2 * pi / 18)
    return art.resize((230, 350) if giant else (143, 211), Image.Resampling.LANCZOS)


def duel(image, draw, seconds, beat, event):
    from PIL import Image

    dunes(draw, seconds)
    stage = min(1, max(0, beat - event))
    defeated = 1 - (1 - stage) ** 3
    david_x = round(43 + 9 * sin(seconds * 1.05) + 18 * min(1, beat / max(1, event)))
    goliath_x = round(270 - 20 * sin(seconds * .25) + 33 * defeated)
    shadow_y = 665
    draw.ellipse((david_x + 15, shadow_y - 10, david_x + 135, shadow_y + 13), fill=(31, 19, 33, 122))
    draw.ellipse((goliath_x - 13, shadow_y - 13, goliath_x + 237, shadow_y + 22), fill=(31, 19, 33, 167))
    pose = int(seconds * 12) % 18
    david = posed_warrior(False, pose)
    giant = posed_warrior(True, pose)
    if defeated:
        giant = giant.rotate(-round(67 * defeated), resample=Image.Resampling.BICUBIC, expand=True)
    image.paste(giant, (goliath_x, shadow_y - giant.height + round(96 * defeated)), giant)
    image.paste(david, (david_x, shadow_y - david.height + round(3 * sin(seconds * 3))), david)
    if 0 < stage < .52:
        progress = stage / .52
        x = david_x + 122 + (goliath_x - david_x - 25) * progress
        y = 483 - 104 * sin(progress * pi) - 174 * progress
        draw.line((x - 21, y + 8, x, y), fill="#ffd9a3", width=3)
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill="#fff1bf")


def orbit_scene(draw, seconds, theme):
    _, _, accent = STYLES[theme]
    center = (270 + 20 * sin(seconds * .4), 450)
    if theme == "workshop":
        for index, radius in enumerate((116, 78, 45)):
            cx, cy = center[0] + (index - 1) * 68, center[1] + 64 * index
            angle = seconds * (.7 if index % 2 else -.7)
            teeth = [(cx + (radius + 9 * (step % 2)) * cos(angle + step * pi / 14),
                      cy + (radius + 9 * (step % 2)) * sin(angle + step * pi / 14))
                     for step in range(28)]
            draw.polygon(teeth, fill=(255, 215, 192, 45), outline=accent, width=2)
            draw.ellipse((cx - 28, cy - 28, cx + 28, cy + 28), outline=accent, width=2)
        return

    if theme == "forest":
        for index, color in enumerate(("#489e83", "#315e64", "#204854")):
            height = 540 + 58 * index
            line = [(x, height + 36 * cos(x / 110 + seconds * (.25 + .09 * index))) for x in range(0, 551, 10)]
            draw.polygon([*line, (550, 790), (0, 790)], fill=color)
        for index in range(3):
            x = 100 + 110 * index + 30 * sin(seconds * .83 + index)
            y = 435 - 68 * index + 20 * cos(seconds * .72 + index)
            wing = 31 + 19 * abs(sin(seconds * 7 + index))
            draw.ellipse((x - wing, y - 35, x, y + 17), fill="#f3c77a", outline=accent)
            draw.ellipse((x, y - 35, x + wing, y + 17), fill="#ed946d", outline=accent)
            draw.line((x, y - 16, x, y + 24), fill="#292c49", width=4)
        return

    if theme == "sea":
        for layer, (height, color) in enumerate(((455, "#246574"), (526, "#184c65"), (633, "#123650"))):
            wave = [(x, height + 28 * sin(x / 78 + seconds * (.44 + .15 * layer)))
                    for x in range(0, WIDTH + 11, 10)]
            draw.polygon([*wave, (WIDTH, 790), (0, 790)], fill=color)
        for index in range(8):
            x = (index * 73 + seconds * (24 + index % 3 * 10)) % (WIDTH + 50) - 25
            y = 429 + index % 4 * 57 + 13 * sin(seconds + index)
            tail = 7 * sin(seconds * 8 + index)
            draw.polygon([(x - 14, y), (x - 30, y - 11 + tail), (x - 30, y + 11 + tail)],
                         fill=(175, 242, 225, 125))
            draw.ellipse((x - 16, y - 9, x + 17, y + 9), fill=accent)
            draw.ellipse((x + 10, y - 2, x + 13, y + 1), fill="#133049")
        return

    for index, radius in enumerate((69, 115, 161)):
        cx, cy = center
        circle = (cx - radius, cy - radius / 1.5, cx + radius, cy + radius / 1.5)
        draw.ellipse(circle, outline=(236, 247, 252, 105), width=2)
        angle = seconds * (1.25 - .23 * index) + index * 1.7
        x, y = cx + radius * cos(angle), cy + radius / 1.5 * sin(angle)
        dot = 7 + index * 4
        draw.ellipse((x - dot, y - dot, x + dot, y + dot), fill=accent)
    cx, cy = center
    draw.ellipse((cx - 57, cy - 57, cx + 57, cy + 57), fill=(7, 17, 59, 230), outline=accent, width=3)
    draw.arc((cx - 49, cy - 49, cx + 49, cy + 49), 200, 292, fill=accent, width=5)


@dataclass
class StoryArtist:
    title: str
    source: str | None
    lines: tuple[str, ...]

    def __post_init__(self):
        from PIL import ImageDraw

        self.theme = theme_for(self.title)
        self.accent = STYLES[self.theme][2]
        if self.theme == "duel":
            self.title = "David y Goliat"
        draft = ImageDraw.Draw(sky(self.theme))
        title_font = font(48, True) if len(self.title) < 24 else font(40, True)
        self.title_font = title_font
        self.heading = wrapped_text(draft, self.title, title_font, 448)
        self.captions = tuple(wrapped_text(draft, line, font(29), 415) for line in self.lines)
        self.event = next((i for i, line in enumerate(self.lines) if "honda" in line.casefold()),
                          max(1, len(self.lines) // 2))

    def frame(self, index, elapsed, duration, seconds, total_duration):
        from PIL import ImageDraw

        image = sky(self.theme).copy()
        draw = ImageDraw.Draw(image, "RGBA")
        atmosphere(draw, self.theme, seconds)
        if self.theme == "duel":
            duel(image, draw, seconds, index + elapsed / duration, self.event)
        else:
            orbit_scene(draw, seconds, self.theme)
        for y in range(670, HEIGHT, 4):
            opacity = int(224 * min(1, (y - 670) / 180))
            draw.rectangle((0, y, WIDTH, y + 3), fill=(12, 15, 33, opacity))

        draw.line((44, 72, 107, 72), fill=self.accent, width=4)
        draw.multiline_text((42, 100), self.heading, font=self.title_font, fill="#fff6e4", spacing=3)
        entry = min(1, elapsed / .22)
        caption_y = 738 + round(15 * (1 - entry))
        draw.rounded_rectangle((35, caption_y - 17, 505, 884), radius=19,
                               fill=(14, 21, 40, 232), outline=(255, 255, 255, 51), width=2)
        draw.multiline_text((60, caption_y), self.captions[index], font=font(29),
                            fill=(252, 248, 238, int(145 + 110 * entry)), spacing=5)
        progress = 449 * min(1, seconds / total_duration)
        draw.rounded_rectangle((45, 902, 494, 906), radius=2, fill=(244, 249, 255, 62))
        if progress > 1:
            draw.rounded_rectangle((45, 902, 45 + progress, 906), radius=2, fill=self.accent)
        if self.source:
            draw.text((45, 917), "Wikipedia · CC BY-SA 4.0", font=font(14), fill="#c9d8e8")
            draw.text((45, 936), self.source.removeprefix("https://"), font=font(13), fill="#aebfcd")
        else:
            draw.text((45, 920), "Relato de ClipFlow", font=font(14), fill="#c9d8e8")
        return image
