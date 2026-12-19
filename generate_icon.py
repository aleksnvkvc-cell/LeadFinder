"""Create a compact black/gold Morpheus M icon (ICO + PNG) for Windows builds.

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
    draw.rounded_rectangle((9, 9, 503, 503), radius=104, fill="#020C08", outline="#29E880", width=21)
    # Oversized M: unmistakable at Windows taskbar resolution.
    lf = font(330)
    bounds = draw.textbbox((0, 0), "M", font=lf, stroke_width=0)
    text_width = bounds[2] - bounds[0]
    x = (width - text_width) / 2 - bounds[0]
    y = (width - (bounds[3] - bounds[1])) / 2 - bounds[1] - 12
    draw.text((x, y), "M", font=lf, fill="#4BFFA2")
    draw.arc((50, 64, 464, 460), 210, 335, fill="#1C9653", width=11)
    draw.line((62, 426, 452, 426), fill="#29E880", width=7)
    im.save(OUT / "morpheus.png", optimize=True)
    im.save(OUT / "morpheus.ico", format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Generated assets/morpheus.png and assets/morpheus.ico")


if __name__ == "__main__":
    build()
