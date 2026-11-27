#!/usr/bin/env python3
"""Generate deterministic M3 AtlasCollector launcher icons (deep indigo bg + atlas node graph + accent pin).

Outputs:
  app/src/main/res/drawable/ic_launcher_background.png   432x432
  app/src/main/res/drawable/ic_launcher_foreground.png   432x432
  app/src/main/res/mipmap-xxhdpi/ic_launcher.png         192x192
  app/src/main/res/mipmap-xxhdpi/ic_launcher_round.png   192x192
"""
import math
import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "app", "src", "main", "res")

BG = (24, 28, 42, 255)
RING = (178, 197, 255, 220)
LINE = (130, 165, 255, 190)
WHITE = (245, 248, 255, 255)
ACCENT = (110, 231, 183, 255)  # Emerald mint collector beacon


def draw_atlas_glyph(draw, size, scale=1.0):
    cx, cy = size / 2.0, size / 2.0
    r_outer = size * 0.24 * scale
    stroke = max(3, int(size * 0.026 * scale))

    # Outer compass/atlas orbit ring
    draw.ellipse(
        [cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer],
        outline=RING,
        width=stroke,
    )

    # 3 connected activity nodes on the orbit + center collector node
    angles = [-60, 65, 195]
    nodes = []
    for deg in angles:
        rad = math.radians(deg)
        nx = cx + math.cos(rad) * r_outer
        ny = cy + math.sin(rad) * r_outer
        nodes.append((nx, ny))

    for nx, ny in nodes:
        draw.line([(cx, cy), (nx, ny)], fill=LINE, width=max(2, stroke - 1))

    node_r = size * 0.042 * scale
    for idx, (nx, ny) in enumerate(nodes):
        col = ACCENT if idx == 0 else WHITE
        draw.ellipse([nx - node_r, ny - node_r, nx + node_r, ny + node_r], fill=col)

    # Center capture capsule node
    center_r = size * 0.068 * scale
    draw.ellipse(
        [cx - center_r, cy - center_r, cx + center_r, cy + center_r],
        fill=WHITE,
    )
    inner_r = size * 0.030 * scale
    draw.ellipse(
        [cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r],
        fill=BG,
    )


def make_background(size=432):
    return Image.new("RGBA", (size, size), BG)


def make_foreground(size=432):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw_atlas_glyph(ImageDraw.Draw(img), size, scale=1.0)
    return img


def make_legacy(size=192, round_mask=False):
    img = Image.new("RGBA", (size, size), BG)
    draw_atlas_glyph(ImageDraw.Draw(img), size, scale=1.22)
    if round_mask:
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.paste(img, (0, 0), mask)
        return out
    return img


def main():
    os.makedirs(os.path.join(RES, "drawable"), exist_ok=True)
    os.makedirs(os.path.join(RES, "mipmap-xxhdpi"), exist_ok=True)
    os.makedirs(os.path.join(RES, "mipmap-anydpi-v26"), exist_ok=True)

    make_background().save(os.path.join(RES, "drawable", "ic_launcher_background.png"))
    make_foreground().save(os.path.join(RES, "drawable", "ic_launcher_foreground.png"))
    make_legacy().save(os.path.join(RES, "mipmap-xxhdpi", "ic_launcher.png"))
    make_legacy(round_mask=True).save(os.path.join(RES, "mipmap-xxhdpi", "ic_launcher_round.png"))
    print("AtlasCollector icons written to", RES)


if __name__ == "__main__":
    main()
