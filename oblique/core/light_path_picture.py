"""Draws a :class:`~oblique.core.light_path.LightPath` as one image: stills joined by lines, light flowing down."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from oblique.core.light_path import LightPath, Step

BACKGROUND = (14, 14, 16)
BORDER = (60, 60, 68)
LINE = (150, 150, 160)
SIDE_LINE = (95, 95, 106)
NAME = (240, 240, 244)
QUIET = (140, 140, 150)
SOUND = (176, 150, 255)  # used for nothing else

FOLD_ABOVE = 24  # steps
FOLD_ALIKE = 3  # so many of a kind are drawn as one
FINISH = "finish"  # the name of bloom and grade drawn as one
MAX_EDGE = 1568  # vision models read an image up to this long without shrinking it
CELL_WIDTHS = (120, 240)
LAST_SCALE = 1.7  # the finished picture against the other stills
GAP = 22
LANE = 14  # width kept free for a line that passes a row
ROW_GAP = 38
MARGIN = 24
HEADER = 44
TEXT = 12
TEXT_LINE = 15
MAX_SOUND_LINES = 3
SUPERSAMPLE = 2  # drawn larger, then reduced, so that lines are smooth


@dataclass
class Node:
    """What is drawn as one still: a step, or several folded into one."""

    steps: list[Step]
    title: str
    inputs: list[int] = field(default_factory=list)  # places in the list of nodes, the main one first

    @property
    def still(self) -> np.ndarray:
        """The last picture of steps in a chain, or all the pictures of steps side by side, laid over each other."""
        names = {step.name for step in self.steps}
        chained = any(link.source in names for step in self.steps for link in step.inputs)
        if chained or len({step.still.shape for step in self.steps}) > 1:
            return self.steps[-1].still
        return np.max([step.still for step in self.steps], axis=0)


def draw_path(path: LightPath, title: str, *, everything: bool = False) -> Image.Image:
    """The picture. Above ``FOLD_ABOVE`` steps, steps of a kind are folded unless *everything* is set."""
    nodes = fold(path.steps, everything)
    return _Picture(nodes, title).draw()


def fold(steps: Sequence[Step], everything: bool = False) -> list[Node]:
    """*steps* as nodes, each after its inputs."""
    group = {step.name: step.name for step in steps}  # the name of the step it is folded into
    users: dict[str, set[str]] = {step.name: set() for step in steps}
    for step in steps:
        for link in step.inputs:
            users[link.source].add(step.name)
    if not everything:
        _fold_chains(steps, users, group)
        if len(steps) > FOLD_ABOVE:
            _fold_alike(steps, users, group)
    members: dict[str, list[Step]] = {}
    for step in steps:
        members.setdefault(_top(group, step.name), []).append(step)
    ordered = [name for name in (step.name for step in steps) if name in members]
    place = {name: index for index, name in enumerate(ordered)}
    nodes = []
    for name in ordered:
        sources = [
            place[_top(group, link.source)]
            for step in members[name]
            for link in step.inputs
            if _top(group, link.source) != name
        ]
        nodes.append(Node(members[name], _title(members[name]), list(dict.fromkeys(sources))))
    return nodes


def _fold_chains(steps: Sequence[Step], users: dict[str, set[str]], group: dict[str, str]) -> None:
    """Fold bloom into the grade it feeds and, above ``FOLD_ABOVE`` steps, a mix into the mix it feeds."""
    kinds = {step.name: step.module for step in steps}
    chains = {("BloomModule", "GradeModule")}
    if len(steps) > FOLD_ABOVE:
        chains.add(("CompositeModule", "CompositeModule"))
    for step in reversed(steps):
        if len(users[step.name]) == 1:
            (user,) = users[step.name]
            if (step.module, kinds[user]) in chains:
                group[step.name] = group[user]


def _fold_alike(steps: Sequence[Step], users: dict[str, set[str]], group: dict[str, str]) -> None:
    """Fold steps of one kind that feed the same step and are made alike, such as 40 lines each with its own place."""
    numbers: dict[tuple, int] = {}  # one for each way to be made: the kind, and how its inputs are made
    made: dict[str, int] = {}
    for step in steps:
        way = (step.module, *(made[link.source] for link in step.inputs))
        made[step.name] = numbers.setdefault(way, len(numbers))
    folded = True
    while folded:  # what feeds a fold may fold next
        folded = False
        alike: dict[tuple, list[str]] = {}
        for step in reversed(steps):
            feeds = frozenset(_top(group, user) for user in users[step.name])
            if feeds and group[step.name] == step.name:
                alike.setdefault((made[step.name], feeds), []).append(step.name)
        for first, *others in alike.values():
            if len(others) + 1 >= FOLD_ALIKE:
                group.update(dict.fromkeys(others, first))
                folded = True


def _top(group: dict[str, str], name: str) -> str:
    while group[name] != name:
        name = group[name]
    return name


def _title(steps: list[Step]) -> str:
    if len(steps) == 1:
        return steps[0].name
    if {step.module for step in steps} == {"BloomModule", "GradeModule"}:
        return FINISH
    kinds = Counter(step.module.removesuffix("Module") for step in steps)
    return ", ".join(f"{count} {kind}" for kind, count in kinds.items())


def sound_lines(node: Node) -> list[tuple[str, bool]]:
    """What moves in *node*: a line for each source, and whether that is the sound."""
    lines: dict[tuple[str, bool], dict[str, None]] = {}
    mixed = len({step.module for step in node.steps}) > 1
    for step in node.steps:
        prefix = f"{step.name}." if mixed else ""
        for sound in step.sound:
            features = ", ".join(feature.replace("_", " ") for feature in sound.features)
            key = (features, True) if sound.field else (f"hears {features}", True)
            lines.setdefault(key, {}).update({prefix + sound.field: None} if sound.field else {})
        if step.moves:
            lines.setdefault(("moves", False), {}).update(dict.fromkeys(prefix + name for name in step.moves))
    shown = [
        (f"{source}: {', '.join(fields)}" if fields else source, heard) for (source, heard), fields in lines.items()
    ]
    shown.sort(key=lambda line: not line[1])
    if len(shown) > MAX_SOUND_LINES:
        shown[MAX_SOUND_LINES - 1 :] = [(f"and {len(shown) - MAX_SOUND_LINES + 1} more", shown[-1][1])]
    return shown


class _Picture:
    def __init__(self, nodes: list[Node], title: str) -> None:
        self.nodes, self.title = nodes, title
        self.rows = _layers(nodes)  # from the top
        self.words = [sound_lines(node) for node in nodes]
        height, width = nodes[-1].still.shape[:2] if nodes else (9, 16)
        self.aspect = width / height
        self.text = [
            TEXT_LINE * (1 + max((len(self.words[i]) for i in row if i >= 0), default=0)) + 8 for row in self.rows
        ]
        # As wide as fits the height that a model can read, and then the width.
        fixed = HEADER + 2 * MARGIN + sum(self.text) + ROW_GAP * (len(self.rows) - 1)
        tall = (MAX_EDGE - fixed) / (len(self.rows) - 1 + LAST_SCALE) * self.aspect
        most = max(sum(i >= 0 for i in row) for row in self.rows)
        wide = (MAX_EDGE - 2 * MARGIN) / most - GAP
        self.cell = int(min(max(min(tall, wide), CELL_WIDTHS[0]), CELL_WIDTHS[1]))
        self.last = int(self.cell * LAST_SCALE)

    def width_of(self, item: int) -> int:
        return LANE if item < 0 else self.last if item == len(self.nodes) - 1 else self.cell

    def draw(self) -> Image.Image:
        place = self._place()
        left = min(x - self.width_of(i) / 2 for i, x in place.items())
        right = max(x + self.width_of(i) / 2 for i, x in place.items())
        shift = MARGIN - left
        width = max(int(right - left) + 2 * MARGIN, 360)
        shift += (width - 2 * MARGIN - (right - left)) / 2
        tops, top = [], HEADER + MARGIN
        for row, text in zip(self.rows, self.text):
            tops.append(top)
            top += self._still_height(row) + text + ROW_GAP
        height = int(top - ROW_GAP + MARGIN)

        s = SUPERSAMPLE
        image = Image.new("RGB", (width * s, height * s), BACKGROUND)
        draw = ImageDraw.Draw(image)
        fonts = ImageFont.load_default(TEXT * s), ImageFont.load_default(16 * s)
        draw.text((MARGIN * s, 14 * s), _cut(self.title, fonts[1], (width - 2 * MARGIN) * s), NAME, fonts[1])

        row_of = {item: number for number, row in enumerate(self.rows) for item in row}
        for (source, target), items in self.lines.items():
            inputs = self.nodes[target].inputs
            main = inputs[0] == source
            spread = (inputs.index(source) + 1) / (len(inputs) + 1) if len(inputs) > 1 else 0.5
            points = []
            for item in items:
                y = tops[row_of[item]]
                x = place[item] + shift
                bottom = y + self._still_height(self.rows[row_of[item]]) + self.text[row_of[item]]
                if item == source:
                    points.append((x, y + self._still_height(self.rows[row_of[item]]) + self._own_text(item)))
                    points.append((x, bottom))
                elif item == target:
                    order = sorted(inputs, key=lambda i: self._entry(i, target, place))
                    spread = (order.index(source) + 1) / (len(order) + 1)
                    points.append((x + (spread - 0.5) * self.width_of(item) * 0.8, y))
                else:
                    points += [(x, y), (x, bottom)]
            _curve(draw, points, s, LINE if main else SIDE_LINE, 2.4 if main else 1.6)

        for number, row in enumerate(self.rows):
            for item in (i for i in row if i >= 0):
                self._node(image, draw, item, place[item] + shift, tops[number], fonts[0])
        return image.reduce(s)

    def _entry(self, source: int, target: int, place: dict[int, float]) -> float:
        """Where the line from *source* comes from, on the row above *target*."""
        return place[self.lines[source, target][-2]]

    def _still_height(self, row: list[int]) -> int:
        return round(max(self.width_of(item) for item in row) / self.aspect)

    def _own_text(self, item: int) -> int:
        return TEXT_LINE * (1 + len(self.words[item])) + 6

    def _node(self, image: Image.Image, draw: ImageDraw.ImageDraw, item: int, x: float, y: float, font) -> None:
        s, node, width = SUPERSAMPLE, self.nodes[item], self.width_of(item)
        height = round(width / self.aspect)
        left, top = round((x - width / 2) * s), round(y * s)
        pile = 0 if node.title == FINISH else min(len(node.steps) - 1, 2)
        for behind in range(pile, 0, -1):
            off = behind * 5 * s
            box = (left + width * s // 2, top + off, left + width * s + off, top + height * s - off)
            draw.rectangle(box, fill=BACKGROUND, outline=BORDER, width=s)
        still = Image.fromarray(node.still).resize((width * s, height * s), Image.Resampling.LANCZOS)
        image.paste(still, (left, top))
        draw.rectangle((left, top, left + width * s, top + height * s), outline=BORDER, width=s)
        room = width * s
        for number, (words, heard) in enumerate(self.words[item], start=1):
            line = top + (height + 4 + number * TEXT_LINE) * s
            draw.text((left, line), _cut(words, font, room), SOUND if heard else QUIET, font)
        draw.text((left, top + (height + 4) * s), _cut(node.title, font, room), NAME, font)
        kind = node.steps[-1].module.removesuffix("Module")
        used = font.getlength(node.title) + 8 * s
        if len(node.steps) == 1 and kind.lower() != node.title.replace("_", "") and used < room * 0.75:
            draw.text((left + used, top + (height + 4) * s), _cut(kind, font, room - used), QUIET, font)

    def _place(self) -> dict[int, float]:
        """The middle of everything on each row, so that lines run as straight as they can."""
        near: dict[int, list[int]] = {}
        self.lines: dict[tuple[int, int], list[int]] = {}
        for line, items in _lines(self.nodes, self.rows).items():
            self.lines[line] = items
            for a, b in zip(items, items[1:]):
                near.setdefault(a, []).append(b)
                near.setdefault(b, []).append(a)
        place: dict[int, float] = {}
        for row in reversed(self.rows):  # the order: under each other from the end up
            row.sort(key=lambda item: _mean([place[n] for n in near.get(item, ()) if n in place]))
            _spread(row, place, self.width_of, near)
        for _ in range(12):
            for row in [*self.rows, *reversed(self.rows)]:
                _spread(row, place, self.width_of, near)
        return place


def _layers(nodes: list[Node]) -> list[list[int]]:
    """The nodes by row, from the top: each as far down as it can be above everything it feeds.

    A line that passes a row has an item of its own there, a negative number.
    """
    depth = [0] * len(nodes)
    for target in range(len(nodes) - 1, -1, -1):
        for source in nodes[target].inputs:
            depth[source] = max(depth[source], depth[target] + 1)
    rows: list[list[int]] = [[] for _ in range(max(depth, default=0) + 1)]
    for index, level in enumerate(depth):
        rows[level].append(index)
    passing = 0
    for target, node in enumerate(nodes):
        for source in node.inputs:
            for level in range(depth[target] + 1, depth[source]):
                passing -= 1
                rows[level].append(passing)
    return rows[::-1]


def _lines(nodes: list[Node], rows: list[list[int]]) -> dict[tuple[int, int], list[int]]:
    """For each link, everything it goes through from its source to its target."""
    level = {item: number for number, row in enumerate(rows) for item in row}
    lines, passing = {}, 0
    for target, node in enumerate(nodes):
        for source in node.inputs:
            between = level[target] - level[source] - 1
            through = [passing - 1 - step for step in range(between)]
            passing -= between
            lines[source, target] = [source, *reversed(through), target]
    return lines


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _spread(row: list[int], place: dict[int, float], width_of, near: dict[int, list[int]]) -> None:
    """Put each item of *row* as close to its neighbours on other rows as the order and the widths allow."""
    offsets, x = [], 0.0
    for number, item in enumerate(row):
        if number:
            x += (width_of(row[number - 1]) + width_of(item)) / 2 + GAP
        offsets.append(x)
    blocks: list[list[float]] = []  # value, weight, count: neighbours that want to overlap move as one
    for item, offset in zip(row, offsets):
        known = [place[n] for n in near.get(item, ()) if n in place]
        blocks.append([_mean(known) - offset, len(known) or 1e-3, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            value, weight, count = blocks.pop()
            under = blocks[-1]
            under[0] = (under[0] * under[1] + value * weight) / (under[1] + weight)
            under[1] += weight
            under[2] += count
    values = [value for value, _, count in blocks for _ in range(int(count))]
    for item, offset, value in zip(row, offsets, values):
        place[item] = value + offset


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
