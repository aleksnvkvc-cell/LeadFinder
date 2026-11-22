"""Create a compact blue/gold LeadFinder LF icon (ICO + PNG) for Windows builds.

Requires Pillow: python -m pip install pillow
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "assets"
OUT.mkdir(exist_ok=True)


def font(size):
    candidates = (
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    )
    for filename in candidates:
        try:
            return ImageFont.truetype(filename, size)
        except OSError:
            continue
    return ImageFont.load_default()


def build():
    width = 512
    im = Image.new("RGBA", (width, width), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((9, 9, 503, 503), radius=104, fill="#061735", outline="#E9B94D", width=21)
    draw.rounded_rectangle((34, 34, 478, 478), radius=86, outline="#1465C4", width=11)
    # LF lettering: bold, high contrast, still clear as a small taskbar icon.
    lf = font(265)
    bounds = draw.textbbox((0, 0), "LF", font=lf, stroke_width=0)
    text_width = bounds[2] - bounds[0]
    x = (width - text_width) / 2 - bounds[0]
    y = (width - (bounds[3] - bounds[1])) / 2 - bounds[1] - 12
    draw.text((x, y), "L", font=lf, fill="#F3F7FF")
    left_width = draw.textlength("L", font=lf)
    draw.text((x + left_width - 8, y), "F", font=lf, fill="#F1BA44")
    draw.arc((53, 285, 472, 466), 5, 177, fill="#E9B94D", width=15)
    im.save(OUT / "leadfinder.png", optimize=True)
    im.save(OUT / "leadfinder.ico", format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Generated assets/leadfinder.png and assets/leadfinder.ico")


if __name__ == "__main__":
    build()
