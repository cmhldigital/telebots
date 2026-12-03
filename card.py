"""Deterministic 4:5 Wish Card rendering with Myanmar text shaping."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from random import Random

import regex
from PIL import Image, ImageDraw, ImageFont, features

ROOT = Path(__file__).resolve().parent
PAPER = "#fcf3db"
INK = "#203a30"
NIGHT = "#13382d"
GOLD = "#e4be77"
CRANBERRY = "#923b40"
SCRIPT_RUNS = regex.compile(r"\p{Script=Myanmar}+|[^\p{Script=Myanmar}]+")
MYANMAR = regex.compile(r"\p{Script=Myanmar}")

SEALS = {
    "en": ("Received at the North Pole", "Stamped by Santa’s elves", "A little Christmas magic"),
    "my": ("မြောက်ဝင်ရိုးစွန်းသို့ ရောက်ရှိပါပြီ", "ဆန်တာ့လက်ထောက်လေးများ တံဆိပ်တုံးထုထားသည်", "ခရစ္စမတ်ရဲ့ မှော်ဆန်တဲ့ အခိုက်အတန့်"),
}


@lru_cache(maxsize=96)
def font(size, myanmar=False, bold=False):
    if myanmar:
        name = "NotoSansMyanmar-Bold.ttf" if bold else "NotoSansMyanmar-Regular.ttf"
    else:
        name = "Inter-ExtraBold.ttf" if bold else "Inter-Regular.ttf"
    path = ROOT / "fonts" / name
    if not path.is_file():
        path = ROOT / name
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)


def star(draw, x, y, radius, fill):
    draw.polygon([
        (x, y-radius), (x+radius//4, y-radius//4), (x+radius, y),
        (x+radius//4, y+radius//4), (x, y+radius), (x-radius//4, y+radius//4),
        (x-radius, y), (x-radius//4, y-radius//4),
    ], fill=fill)


def runs(text, size, bold):
    return [(part, font(size, bool(MYANMAR.match(part)), bold))
            for part in SCRIPT_RUNS.findall(text)]


def width(text, size, bold=False):
    return sum(face.getlength(part) for part, face in runs(text, size, bold))


def line_bounds(text, size, bold=False):
    boxes = [face.getbbox(part, anchor="ls") for part, face in runs(text, size, bold)]
    return min(box[1] for box in boxes), max(box[3] for box in boxes)


def draw_line(draw, y, text, size, fill, bold=False):
    x = 540 - width(text, size, bold) / 2
    for part, face in runs(text, size, bold):
        draw.text((x, y), part, font=face, anchor="ls", fill=fill)
        x += face.getlength(part)


def center_line(draw, y, text, start, max_width, fill, bold=False):
    for size in range(start, 19, -2):
        if width(text, size, bold) <= max_width:
            top, bottom = line_bounds(text, size, bold)
            draw_line(draw, y - (top + bottom) / 2, text, size, fill, bold)
            return
    raise ValueError("Card title does not fit.")


def wrap(text, size, max_width):
    words = regex.findall(r"\S+\s*", text)
    lines, line = [], ""
    # Split long unspaced runs at grapheme boundaries only when necessary.
    units = [
        part for word in words for part in
        (regex.findall(r"\X", word) if width(word.strip(), size) > max_width else [word])
    ]
    for unit in units:
        candidate = (line + unit).lstrip()
        if line.strip() and width(candidate.rstrip(), size) > max_width:
            lines.append(line.rstrip())
            line = unit.lstrip()
        else:
            line = candidate
    if line.strip():
        lines.append(line.rstrip())
    return lines


def wish_body(draw, text):
    for size in range(62, 21, -2):
        lines = wrap(text, size, 735)
        bounds = [line_bounds(line, size) for line in lines]
        gap = round(size * 0.43)
        total = sum(bottom - top for top, bottom in bounds) + (len(lines) - 1) * gap
        if total <= 280:
            y = 683 - total / 2
            for line, (top, bottom) in zip(lines, bounds):
                draw_line(draw, y - top, line, size, INK)
                y += bottom - top + gap
            return
    raise ValueError("Wish text does not fit the card.")


def render(name, wish, code, language, demo=False, logo=None):
    if not features.check("raqm"):
        raise RuntimeError("Pillow needs RAQM support to render Myanmar text.")
    image = Image.new("RGB", (1080, 1350), NIGHT)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((32, 32, 1048, 1318), radius=45, outline=GOLD, width=3)
    draw.rounded_rectangle((49, 49, 1031, 1301), radius=37, outline="#66836a", width=2)
    rng = Random(18)
    for _ in range(92):
        x, y = rng.randint(67, 1013), rng.randint(67, 1283)
        if 106 < x < 974 and 110 < y < 1180:
            continue
        star(draw, x, y, rng.randint(2, 8), rng.choice(("#78957a", "#b18954", "#e7cc92")))

    draw.rounded_rectangle((394, 96, 686, 157), radius=30, fill=GOLD)
    draw.text((540, 126), "CALL & WISH", font=font(27, bold=True), fill=NIGHT, anchor="mm")
    draw.rounded_rectangle((105, 213, 975, 1095), radius=88, fill=PAPER, outline=GOLD, width=4)
    draw.rounded_rectangle((124, 233, 956, 1075), radius=70, outline="#d5b886", width=2)
    star(draw, 540, 302, 24, CRANBERRY)
    heading = "Official Christmas Wish" if language == "en" else "ခရစ္စမတ်ဆုတောင်းကတ်"
    who = f"{name}’s" if language == "en" else name
    center_line(draw, 386, who, 78, 720, INK, True)
    center_line(draw, 480, heading, 55, 760, INK, True)
    draw.line((293, 534, 787, 534), fill="#c5aa74", width=2)
    wish_body(draw, wish)
    draw.line((293, 832, 787, 832), fill="#c5aa74", width=2)

    draw.ellipse((499, 863, 581, 945), fill=CRANBERRY, outline="#ad654f", width=4)
    draw.ellipse((507, 871, 573, 937), outline=GOLD, width=2)
    star(draw, 540, 904, 26, GOLD)
    seal = SEALS[language][int(code[-2:], 16) % len(SEALS[language])]
    center_line(draw, 990, seal, 34, 745, CRANBERRY)

    if logo:
        with Image.open(logo) as source:
            brand = source.convert("RGBA")
        brand.thumbnail((330, 86), Image.Resampling.LANCZOS)
        draw.rounded_rectangle((353, 1110, 727, 1212), radius=19, fill=PAPER)
        image.paste(brand, (540 - brand.width // 2, 1161 - brand.height // 2), brand)
    else:
        draw.text((540, 1166), "marketplace by City Mart", font=font(34, bold=True),
                  fill=PAPER, anchor="mm")
    draw.text((112, 1252), "#CallAndWish", font=font(27), fill=GOLD, anchor="lm")
    draw.text((968, 1252), code, font=font(27, bold=True), fill=GOLD, anchor="rm")
    if demo:
        draw.text((540, 1119 if not logo else 193), "DEMO  •  SAMPLE CARD", font=font(16, bold=True),
                  fill=GOLD, anchor="mm")

    output = BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    return output
