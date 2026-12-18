"""Generate PhoneSync icon binaries from code (keeps the repo text-only).

Run before PyInstaller in CI: python packaging/generate_icons.py
Produces assets/icon-512.png, icon-256.png, favicon.png, icon.ico, icon.icns
and frontend/public/favicon.png.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SIZE = 1024


def _lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_icon(size: int = SIZE) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    # Gradient background clipped to a rounded square.
    gradient = Image.new("RGB", (size, size))
    top, mid, bottom = (10, 132, 255), (94, 92, 230), (175, 82, 222)
    px = gradient.load()
    for y in range(size):
        t = y / size
        color = _lerp(top, mid, t * 2) if t < 0.5 else _lerp(mid, bottom, (t - 0.5) * 2)
        for x in range(size):
            px[x, y] = color
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size, size], radius=size // 4, fill=255)
    img.paste(gradient, (0, 0), mask)

    d = ImageDraw.Draw(img)
    s = size / 512
    # Phone outline.
    d.rounded_rectangle(
        [170 * s, 105 * s, 342 * s, 407 * s], radius=34 * s, fill=(255, 255, 255, 235)
    )
    # Screen sky.
    for i in range(int(150 * s)):
        y = 120 * s + i
        d.line([(185 * s, y), (327 * s, y)], fill=_lerp((80, 170, 255), (170, 220, 255), i / (150 * s)))
    # Sun + mountains.
    d.ellipse([272 * s, 140 * s, 312 * s, 180 * s], fill=(255, 214, 90))
    d.polygon([(185 * s, 392 * s), (245 * s, 300 * s), (290 * s, 352 * s), (327 * s, 392 * s)], fill=(30, 90, 60))
    d.polygon([(185 * s, 392 * s), (220 * s, 330 * s), (262 * s, 392 * s)], fill=(20, 70, 48))
    # Home indicator.
    d.rounded_rectangle([226 * s, 402 * s, 286 * s, 410 * s], radius=4 * s, fill=(120, 120, 140))
    return img


def main() -> None:
    icon = draw_icon()
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    icon.resize((512, 512), Image.LANCZOS).save(assets / "icon-512.png")
    icon.resize((256, 256), Image.LANCZOS).save(assets / "icon-256.png")
    icon.resize((64, 64), Image.LANCZOS).save(assets / "favicon.png")
    icon.save(
        assets / "icon.ico",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    try:
        icon.save(assets / "icon.icns")
    except Exception as exc:  # icns needs specific sizes on some Pillow builds
        print(f"icns skipped: {exc}")
    public = ROOT / "frontend" / "public"
    public.mkdir(parents=True, exist_ok=True)
    icon.resize((64, 64), Image.LANCZOS).save(public / "favicon.png")
    print("icons generated")


if __name__ == "__main__":
    main()
