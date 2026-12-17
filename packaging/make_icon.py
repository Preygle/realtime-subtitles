"""Draw the app icon (src/rtsubs/ui/icon.ico, extension/icons): two subtitle bars on a dark tile.

    python packaging/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "src" / "rtsubs" / "ui" / "icon.ico"


def draw(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 256
    d.rounded_rectangle([8 * s, 8 * s, 248 * s, 248 * s], radius=52 * s, fill=(28, 32, 44))
    # A "screen" glow at the top, like a video above the captions.
    d.rounded_rectangle([36 * s, 40 * s, 220 * s, 128 * s], radius=18 * s, fill=(60, 92, 150))
    d.ellipse([150 * s, 58 * s, 196 * s, 104 * s], fill=(240, 160, 90))
    # Committed caption line (white) and live line (blue), as in the overlay.
    d.rounded_rectangle([40 * s, 150 * s, 216 * s, 176 * s], radius=13 * s, fill=(245, 245, 245))
    d.rounded_rectangle([64 * s, 192 * s, 192 * s, 218 * s], radius=13 * s, fill=(160, 190, 235))
    return img


EXTENSION_ICONS = Path(__file__).resolve().parents[1] / "extension" / "icons"

if __name__ == "__main__":
    art = draw()
    art.save(OUT, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", OUT)
    EXTENSION_ICONS.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 48, 128):
        art.resize((size, size), Image.LANCZOS).save(EXTENSION_ICONS / f"icon{size}.png")
    print("wrote", EXTENSION_ICONS)
