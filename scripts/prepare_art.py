"""Turn the source artwork in art-source/ into web-ready images in frontend/public/art/.

    backend/.venv/Scripts/python scripts/prepare_art.py      (run from the repo root)

- tarnished.jpg (figure on a plain light background) -> tarnished.webp with transparency.
  Background removal without an AI model: every pixel connected to the image border whose
  colour is close to the background colour becomes transparent. Grey areas *inside* the
  figure are untouched because they are not connected to the border. The outline is
  feathered and "de-matted" (the background colour is subtracted from semi-transparent edge
  pixels) so light hair and fur don't keep a grey halo on a dark page.
- limgrave.jpg -> limgrave.webp (compressed; the page darkens and blurs it anyway).

The originals stay in art-source/ (git-ignored). Needs Pillow and numpy.
"""

from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "art-source"
OUT = ROOT / "frontend" / "public" / "art"

HARD = 14  # colour distance from the background below which a border-connected pixel is background
SOFT = 40  # distance above which an edge pixel is fully opaque; in between = partly transparent


def background_colour(rgb: np.ndarray) -> np.ndarray:
    """Median colour of the outermost 4-pixel frame."""
    frame = np.concatenate(
        [rgb[:4].reshape(-1, 3), rgb[-4:].reshape(-1, 3),
         rgb[:, :4].reshape(-1, 3), rgb[:, -4:].reshape(-1, 3)]
    )
    return np.median(frame, axis=0)


def border_connected(candidate: np.ndarray) -> np.ndarray:
    """Flood fill (4-neighbour) from every border pixel through `candidate` pixels."""
    h, w = candidate.shape
    seen = np.zeros_like(candidate, dtype=bool)
    queue: deque[tuple[int, int]] = deque()
    for y in range(h):
        for x in (0, w - 1):
            if candidate[y, x] and not seen[y, x]:
                seen[y, x] = True
                queue.append((y, x))
    for x in range(w):
        for y in (0, h - 1):
            if candidate[y, x] and not seen[y, x]:
                seen[y, x] = True
                queue.append((y, x))
    while queue:
        y, x = queue.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and candidate[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True
                queue.append((ny, nx))
    return seen


def enclosed_holes(candidate: np.ndarray, min_size: int) -> np.ndarray:
    """Connected regions of `candidate` with at least `min_size` pixels (e.g. the gap
    between an arm and the body: background colour, but not connected to the border)."""
    h, w = candidate.shape
    seen = np.zeros_like(candidate, dtype=bool)
    holes = np.zeros_like(candidate, dtype=bool)
    for sy, sx in zip(*np.nonzero(candidate), strict=True):
        if seen[sy, sx]:
            continue
        region = [(sy, sx)]
        seen[sy, sx] = True
        queue = deque(region)
        while queue:
            y, x = queue.popleft()
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and candidate[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    queue.append((ny, nx))
                    region.append((ny, nx))
        if len(region) >= min_size:
            ys, xs = zip(*region, strict=True)
            holes[list(ys), list(xs)] = True
    return holes


def cut_out(path: Path) -> Image.Image:
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    bg = background_colour(rgb)
    distance = np.abs(rgb - bg).max(axis=2)  # 0 = exactly the background colour

    # 1) Background = loosely bg-coloured pixels that are connected to the border.
    background = border_connected(distance < SOFT)
    # ...plus enclosed patches that are almost exactly the background colour and big enough
    # not to be armour detail (flat studio grey never occurs inside the figure).
    background |= enclosed_holes((distance < HARD) & ~background, min_size=60)

    # 2) Alpha: inside the background region, fade from 0 (at HARD) to 1 (at SOFT);
    #    everything else (the figure) stays fully opaque.
    alpha = np.ones(distance.shape, dtype=np.float32)
    ramp = np.clip((distance - HARD) / (SOFT - HARD), 0.0, 1.0)
    alpha[background] = ramp[background]

    # 3) Slight blur of the alpha only, for a soft (not jagged) outline.
    alpha_img = Image.fromarray((alpha * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    alpha = np.asarray(alpha_img).astype(np.float32) / 255.0
    alpha[background & (distance < HARD)] = 0.0  # keep the far background fully clear

    # 4) De-matte: observed = a * true + (1 - a) * bg  =>  true = (observed - (1 - a) * bg) / a
    a = alpha[..., None]
    safe = np.where(a > 0.05, a, 1.0)
    colour = np.where(a > 0.05, (rgb - (1.0 - a) * bg) / safe, rgb)
    colour = np.clip(colour, 0, 255)

    rgba = np.dstack([colour, alpha * 255]).astype(np.uint8)
    image = Image.fromarray(rgba, "RGBA")
    return image.crop(image.getbbox())  # trim the empty margins


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    figure = cut_out(SOURCE / "tarnished.jpg")
    figure.save(OUT / "tarnished.webp", "WEBP", quality=90, method=6)
    print(f"tarnished.webp  {figure.size}  {(OUT / 'tarnished.webp').stat().st_size // 1024} KB")

    landscape = Image.open(SOURCE / "limgrave.jpg").convert("RGB")
    landscape.save(OUT / "limgrave.webp", "WEBP", quality=85, method=6)
    print(f"limgrave.webp   {landscape.size}  {(OUT / 'limgrave.webp').stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
