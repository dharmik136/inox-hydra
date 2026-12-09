"""
Render the Inox Hydra mark as the extension's icons.
====================================================
One source for the icon, so the toolbar, the popup and the store listing can
never drift apart. The mark is the one the popup already wears (popup.html,
`.logo`): a white "IH" monogram on a 135 degree gradient from sky (#0ea5e9) to
indigo (#6366f1), with rounded corners. At 16 pixels the two letters are
unreadable, so that size carries a single "H".

Usage:
    python tools/render_extension_icons.py
        Renders icon-16, icon-48 and icon-128 into studio/extension/icons/.

    python tools/render_extension_icons.py --listing <dir>
        Also writes the store listing images there: a 128 (Chrome store icon)
        and a 300 (Edge store logo). These are not part of the package.

Pillow is a project dependency, so this runs with the project interpreter.
"""

import argparse
import os

from PIL import Image, ImageDraw, ImageFont

# The mark, read from popup.html's `.logo`.
SKY = (0x0E, 0xA5, 0xE9)      # #0ea5e9, the gradient start (top left)
INDIGO = (0x63, 0x66, 0xF1)   # #6366f1, the gradient end (bottom right)
CORNER_RATIO = 7 / 32         # border-radius 7px on the popup's 32px tile
SUPERSAMPLE = 4               # render large, then shrink, for clean edges

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
EXT_ICONS_DIR = os.path.join(PROJECT_ROOT, "studio", "extension", "icons")

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]


def _load_font(pixels):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, pixels)
    raise RuntimeError(
        "No bold sans font found. Install one of: %s" % ", ".join(FONT_CANDIDATES)
    )


def _gradient(size):
    """A 135 degree linear gradient: sky at the top left, indigo at the bottom right."""
    image = Image.new("RGB", (size, size))
    pixels = image.load()
    span = 2 * (size - 1) if size > 1 else 1
    for y in range(size):
        for x in range(size):
            t = (x + y) / span
            pixels[x, y] = (
                round(SKY[0] + (INDIGO[0] - SKY[0]) * t),
                round(SKY[1] + (INDIGO[1] - SKY[1]) * t),
                round(SKY[2] + (INDIGO[2] - SKY[2]) * t),
            )
    return image


def _rounded_alpha(size, radius):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def render(size):
    """Return the mark as an RGBA image of the given pixel size."""
    big = size * SUPERSAMPLE
    tile = _gradient(big).convert("RGBA")
    tile.putalpha(_rounded_alpha(big, round(big * CORNER_RATIO)))

    text = "H" if size <= 16 else "IH"
    draw = ImageDraw.Draw(tile)

    # Fit the monogram to about 58 percent of the tile height, backing off if it
    # would crowd the edges.
    font_px = int(big * 0.58)
    font = _load_font(font_px)
    for _ in range(14):
        box = draw.textbbox((0, 0), text, font=font)
        text_w, text_h = box[2] - box[0], box[3] - box[1]
        if text_w > big * 0.82 or text_h > big * 0.66:
            font_px = int(font_px * 0.92)
            font = _load_font(font_px)
        else:
            break

    box = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = box[2] - box[0], box[3] - box[1]
    x = (big - text_w) / 2 - box[0]
    y = (big - text_h) / 2 - box[1]
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))

    return tile.resize((size, size), Image.LANCZOS)


def main():
    parser = argparse.ArgumentParser(description="Render the Inox Hydra extension icons.")
    parser.add_argument("--listing", metavar="DIR", help="also write 128 and 300 store listing images here")
    args = parser.parse_args()

    os.makedirs(EXT_ICONS_DIR, exist_ok=True)
    for size in (16, 48, 128):
        path = os.path.join(EXT_ICONS_DIR, "icon-%d.png" % size)
        render(size).save(path)
        print("wrote %s (%d bytes)" % (path, os.path.getsize(path)))

    if args.listing:
        os.makedirs(args.listing, exist_ok=True)
        for size in (128, 300):
            path = os.path.join(args.listing, "inox-hydra-%d.png" % size)
            render(size).save(path)
            print("wrote %s (%d bytes)" % (path, os.path.getsize(path)))


if __name__ == "__main__":
    main()
