"""Turns the frames of the screenshot story into the README's demo GIF.

Run after `npm --prefix frontend run screenshots`:

    uv run python scripts/make_demo_gif.py

The frames are full-size PNGs (frontend/test-results/demo-frames). A GIF has at most
256 colours per frame, so each one is scaled down and gets its own palette: the UI's
flat colours survive that well, and the file stays small enough for a README.
"""

from pathlib import Path

from PIL import Image

FRAMES = Path("frontend/test-results/demo-frames")
OUT = Path("docs/images/demo.gif")
WIDTH = 960
# How long each moment stays, in milliseconds: long enough to read, in story order.
HOLD = [1600, 2200, 2000, 2400, 1800, 2000, 2000, 2400, 2600]


def main() -> None:
    paths = sorted(FRAMES.glob("*.png"))
    if not paths:
        raise SystemExit(
            f"No frames in {FRAMES}: run `npm --prefix frontend run screenshots` first."
        )
    frames = []
    for path in paths:
        image = Image.open(path).convert("RGB")
        height = round(image.height * WIDTH / image.width)
        image = image.resize((WIDTH, height), Image.Resampling.LANCZOS)
        frames.append(
            image.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        )
    durations = [HOLD[i] if i < len(HOLD) else 2000 for i in range(len(frames))]
    frames[0].save(
        OUT, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True
    )
    print(f"{OUT}: {len(frames)} frames, {OUT.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
