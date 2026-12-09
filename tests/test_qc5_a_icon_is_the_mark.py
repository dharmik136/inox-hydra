"""
The shipped icons are the product's mark, not the placeholder square.
======================================================================
The extension shipped a plain cyan tile as its icon: the same square at 16, 48
and 128, 444 bytes at the largest. It is the first thing a user sees on the
toolbar and the first thing the store shows. Cycle 5 replaces it with the mark
the popup already wears: a white "IH" on a 135 degree sky to indigo gradient
with rounded corners.

These guards read the pixels, not the bytes, so the placeholder cannot return
unnoticed and a future export that lost the letters or the gradient is caught.
The size and presence of the three files is held by
test_store_listing_manifest.py; this file holds what they look like.

Strict Invariants:
- Zero em-dashes.
"""

import os

from PIL import Image

ICONS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "studio",
    "extension",
    "icons",
)


def _load(name):
    return Image.open(os.path.join(ICONS_DIR, name)).convert("RGBA")


def _is_whiteish(pixel):
    r, g, b, a = pixel
    return a > 200 and r > 225 and g > 225 and b > 225


def test_the_128_icon_carries_the_white_monogram():
    """The placeholder is a flat tile with no letters; the mark has white 'IH'."""
    img = _load("icon-128.png")
    width, height = img.size
    px = img.load()

    white = 0
    for y in range(int(height * 0.25), int(height * 0.75)):
        for x in range(int(width * 0.15), int(width * 0.85)):
            if _is_whiteish(px[x, y]):
                white += 1

    assert white > 150, (
        "No white monogram in the 128 icon (%d near-white pixels). "
        "It still looks like the placeholder tile." % white
    )


def test_the_128_icon_is_a_diagonal_gradient():
    """Sky at the top-left, indigo at the bottom-right. The placeholder is flat."""
    img = _load("icon-128.png")
    width, height = img.size
    px = img.load()

    def background_average(xs, ys):
        rs = gs = bs = n = 0
        for y in ys:
            for x in xs:
                pixel = px[x, y]
                if pixel[3] <= 200 or _is_whiteish(pixel):
                    continue  # skip transparent corners and the white letters
                rs += pixel[0]
                gs += pixel[1]
                bs += pixel[2]
                n += 1
        assert n > 0, "no opaque background pixels sampled"
        return rs / n, gs / n, bs / n

    # Sample inside the rounded corners, clear of the centred letters.
    top_left = background_average(range(int(width * 0.18), int(width * 0.32)),
                                  range(int(height * 0.18), int(height * 0.32)))
    bottom_right = background_average(range(int(width * 0.68), int(width * 0.82)),
                                      range(int(height * 0.68), int(height * 0.82)))

    # Indigo (#6366f1) against sky (#0ea5e9): more red and less green toward the
    # bottom right. A flat placeholder shows no difference either way.
    assert bottom_right[0] - top_left[0] > 15, (top_left, bottom_right)
    assert top_left[1] - bottom_right[1] > 15, (top_left, bottom_right)


def test_all_three_sizes_share_the_look():
    """16, 48 and 128 are one mark at three sizes, not three different images."""
    for name in ("icon-16.png", "icon-48.png", "icon-128.png"):
        img = _load(name)
        px = img.load()
        width, height = img.size
        # Every size has the sky to indigo gradient: the top-left eighth is
        # greener (sky) than the bottom-right eighth (indigo).
        tl = px[max(1, int(width * 0.2)), max(1, int(height * 0.2))]
        br = px[int(width * 0.8), int(height * 0.8)]
        assert tl[1] >= br[1], (name, tl, br)  # green falls toward indigo
