"""Render the demo terminal transcript to an SVG and a GIF.

Pillow is used for the GIF only. It is not a runtime dependency of the package.
Usage: python scripts/render_terminal_recording.py transcript.txt docs/demo-terminal.svg docs/demo-terminal.gif
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_PATH = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf"
FONT_FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
WIDTH = 1100
PAD_X = 22
PAD_Y = 18
BAR = 36
LINE = 22
SIZE = 15


def _font() -> ImageFont.FreeTypeFont:
    path = FONT_PATH if Path(FONT_PATH).exists() else FONT_FALLBACK
    return ImageFont.truetype(path, SIZE)


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        if raw == "" or font.getlength(raw) <= width:
            lines.append(raw)
            continue
        current = ""
        for word in raw.split(" "):
            trial = word if not current else current + " " + word
            if font.getlength(trial) <= width:
                current = trial
                continue
            if current:
                lines.append(current)
            current = word
        if current:
            lines.append(current)
    return lines


def _frame(lines: list[str], shown: int, font: ImageFont.FreeTypeFont) -> Image.Image:
    height = BAR + PAD_Y * 2 + LINE * max(shown, 1)
    image = Image.new("RGB", (WIDTH, height), "#1c1915")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, WIDTH - 1, height - 1), radius=12, outline="#3a342c")
    for index, color in enumerate(("#8d3b2c", "#8a5b10", "#1d6b45")):
        x = 16 + index * 18
        draw.ellipse((x, 14, x + 10, 24), fill=color)
    draw.text((78, 10), "llm-offramp-audit --demo", fill="#a39886", font=font)
    y = BAR + 8
    for line in lines[:shown]:
        color = "#f3e6c8"
        if line.startswith("$"):
            color = "#d7e7cf"
        elif line.startswith("WARNING"):
            color = "#f0c36a"
        elif line.startswith("SYNTHETIC"):
            color = "#f3e6c8"
        elif "difference:" in line:
            color = "#b7d7c4"
        draw.text((PAD_X, y), line, fill=color, font=font)
        y += LINE
    return image


def _svg(lines: list[str]) -> str:
    height = BAR + PAD_Y * 2 + LINE * len(lines)
    body = [
        "<?xml version='1.0' encoding='UTF-8'?>",
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{WIDTH}' height='{height}' viewBox='0 0 {WIDTH} {height}'>",
        "<rect width='100%' height='100%' rx='12' fill='#1c1915'/>",
        "<circle cx='22' cy='18' r='5' fill='#8d3b2c'/>",
        "<circle cx='40' cy='18' r='5' fill='#8a5b10'/>",
        "<circle cx='58' cy='18' r='5' fill='#1d6b45'/>",
        "<text x='78' y='23' fill='#a39886' font-family='JetBrains Mono, DejaVu Sans Mono, monospace' font-size='14'>llm-offramp-audit --demo</text>",
    ]
    y = BAR + 22
    for line in lines:
        safe = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        fill = "#f3e6c8"
        if line.startswith("$"):
            fill = "#d7e7cf"
        elif line.startswith("WARNING"):
            fill = "#f0c36a"
        body.append(
            f"<text x='{PAD_X}' y='{y}' fill='{fill}' font-family='JetBrains Mono, DejaVu Sans Mono, monospace' font-size='15'>{safe}</text>"
        )
        y += LINE
    body.append("</svg>")
    body.append("")
    return "\n".join(body)


def main() -> None:
    transcript, svg_path, gif_path = sys.argv[1:]
    font = _font()
    lines = _wrap(
        Path(transcript).read_text(encoding="utf-8").rstrip("\n"), font, WIDTH - PAD_X * 2
    )
    Path(svg_path).write_text(_svg(lines), encoding="utf-8")
    frames: list[Image.Image] = []
    for count in range(1, len(lines) + 1):
        frames.append(_frame(lines, count, font))
    final_size = frames[-1].size
    padded: list[Image.Image] = []
    for frame in frames:
        if frame.size == final_size:
            padded.append(frame)
            continue
        canvas = Image.new("RGB", final_size, "#1c1915")
        canvas.paste(frame, (0, 0))
        padded.append(canvas)
    # Frame 0 is the finished transcript so a still preview is readable.
    ordered = [padded[-1], *padded]
    durations = [1800] + [70] * (len(padded) - 1) + [1800]
    ordered[0].save(
        gif_path,
        save_all=True,
        append_images=ordered[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )


if __name__ == "__main__":
    main()
