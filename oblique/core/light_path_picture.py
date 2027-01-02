"""Draws a :class:`~oblique.core.light_path.LightPath` as one image: stills joined by lines, light flowing down."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw, ImageFont

from oblique.core.light_path import LightPath
from oblique.core.light_path_layout import FINISH, Box, Node, fold, lay_out, sound_lines

BACKGROUND = (14, 14, 16)
BORDER = (60, 60, 68)
LINE = (150, 150, 160)
SIDE_LINE = (95, 95, 106)
NAME = (240, 240, 244)
QUIET = (140, 140, 150)
SOUND = (176, 150, 255)  # used for nothing else

MAX_EDGE = 1568  # vision models read an image up to this long without shrinking it
MARGIN = 24
HEADER = 44
LEAST_WIDTH = 360
TEXT = 12
TEXT_LINE = 15
SUPERSAMPLE = 2  # drawn larger, then reduced, so that lines are smooth


def draw_path(path: LightPath, title: str, *, everything: bool = False) -> Image.Image:
    """The picture. Steps of a large patch are folded (see :func:`fold`) unless *everything* is set."""
    nodes = fold(path.steps, everything)
    room = MAX_EDGE - 2 * MARGIN
    tall, wide = path.steps[-1].still.shape[:2]
    layout = lay_out(nodes, wide / tall, width=room, height=room - HEADER, text_line=TEXT_LINE)
    width = max(layout.width + 2 * MARGIN, LEAST_WIDTH)
    left, top = (width - layout.width) / 2, HEADER + MARGIN

    s = SUPERSAMPLE
    image = Image.new("RGB", (width * s, (layout.height + top + MARGIN) * s), BACKGROUND)
    draw = ImageDraw.Draw(image)
    large = ImageFont.load_default(16 * s)
    draw.text((MARGIN * s, 14 * s), _cut(title, large, (width - 2 * MARGIN) * s), NAME, large)
    for line in layout.lines:
        points = [(x + left, y + top) for x, y in line.points]
        _curve(draw, points, s, LINE if line.main else SIDE_LINE, 2.4 if line.main else 1.6)
    font = ImageFont.load_default(TEXT * s)
    for node, box in zip(nodes, layout.boxes):
        _node(image, draw, node, Box(box.x + left, box.y + top, box.width, box.height), font)
    return image.reduce(s)


def _node(image: Image.Image, draw: ImageDraw.ImageDraw, node: Node, box: Box, font) -> None:
    s, width, height = SUPERSAMPLE, box.width, box.height
    left, top = round(box.x * s), round(box.y * s)
    pile = 0 if node.title == FINISH else min(len(node.steps) - 1, 2)
    for behind in range(pile, 0, -1):
        off = behind * 5 * s
        edge = (left + width * s // 2, top + off, left + width * s + off, top + height * s - off)
        draw.rectangle(edge, fill=BACKGROUND, outline=BORDER, width=s)
    still = Image.fromarray(node.still).resize((width * s, height * s), Image.Resampling.LANCZOS)
    image.paste(still, (left, top))
    draw.rectangle((left, top, left + width * s, top + height * s), outline=BORDER, width=s)
    room = width * s
    for number, (words, heard) in enumerate(sound_lines(node), start=1):
        line = top + (height + 4 + number * TEXT_LINE) * s
        draw.text((left, line), _cut(words, font, room), SOUND if heard else QUIET, font)
    draw.text((left, top + (height + 4) * s), _cut(node.title, font, room), NAME, font)
    used = font.getlength(node.title) + 8 * s
    if node.kind and used < room * 0.75:
        draw.text((left + used, top + (height + 4) * s), _cut(node.kind, font, room - used), QUIET, font)


def _curve(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], s: int, colour, width: float) -> None:
    """A line through *points* that leaves and enters each of them going down, with an arrow at the end."""
    dots = [points[0]]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        for step in range(1, 17):
            u = step / 16
            dots.append((x0 + (x1 - x0) * (0.5 - 0.5 * math.cos(math.pi * u)), y0 + (y1 - y0) * u))
    draw.line([(x * s, y * s) for x, y in dots], colour, round(width * s), "curve")
    x, y = points[-1]
    draw.polygon([(x * s, y * s), ((x - 4) * s, (y - 7) * s), ((x + 4) * s, (y - 7) * s)], colour)


def _cut(words: str, font, room: float) -> str:
    if font.getlength(words) <= room:
        return words
    while words and font.getlength(words + "\u2026") > room:
        words = words[:-1]
    return words.rstrip() + "\u2026"
