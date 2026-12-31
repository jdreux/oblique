"""Where the stills of a light path go, for a picture and for the page alike.

:func:`fold` turns the steps of a large patch into fewer nodes, and :func:`lay_out` gives each node a
box and each link a line. Light flows down, and the finished picture is last and largest. :func:`lay_across`
does the same from left to right, for the plane of the page's map.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from oblique.core.light_path import Step

FOLD_ABOVE = 24  # steps
FOLD_ALIKE = 3  # so many of a kind are drawn as one
FINISH = "finish"  # the name of bloom and grade drawn as one
CELL_WIDTHS = (120, 240)
LAST_SCALE = 1.7  # the finished picture against the other stills
GAP = 22
LANE = 14  # width kept free for a line that passes a row
ROW_GAP = 38
MAX_SOUND_LINES = 3
# Of the map, whose pixels are those of a zoom of 1:
MAP_CELL = 200
MAP_CELL_GROWS = 14  # with each column, towards the finished picture
MAP_LAST = 640
MAP_GAPS = (64, 74)  # between columns, and between stills on top of each other, with room for a name


@dataclass
class Node:
    """What is drawn as one still: a step, or several folded into one."""

    steps: list[Step]
    title: str
    inputs: list[int] = field(default_factory=list)  # places in the list of nodes, the main one first

    @property
    def shown(self) -> list[Step]:
        """The steps whose pictures are its face, laid over each other: the last of a chain, or all side by side."""
        names = {step.name for step in self.steps}
        chained = any(link.source in names for step in self.steps for link in step.inputs)
        return self.steps[-1:] if chained else self.steps

    @property
    def still(self) -> np.ndarray:
        stills = [step.still for step in self.shown]
        return stills[-1] if len({still.shape for still in stills}) > 1 else np.max(stills, axis=0)

    @property
    def kind(self) -> str:
        """The class of a single step, or nothing where its name says the same."""
        kind = self.steps[0].module.removesuffix("Module")
        return "" if len(self.steps) > 1 or kind.lower() == self.title.replace("_", "") else kind


@dataclass
class Box:
    """Where a still goes, in pixels. Its words are under it."""

    x: float
    y: float
    width: int
    height: int


@dataclass
class Line:
    """A link, as the points it passes on its way down."""

    source: int
    target: int
    main: bool  # into the first input of the target
    points: list[tuple[float, float]]


@dataclass
class Layout:
    width: int
    height: int
    boxes: list[Box]  # by node
    lines: list[Line]


def lay_out(
    nodes: Sequence[Node], aspect: float, *, width: float, height: float | None = None, text_line: int = 15
) -> Layout:
    """Place *nodes* within *width* and *height* where stills of the least size allow it.

    *aspect* is the width of a still over its height, and *text_line* the height of a line of words.
    """
    return _Rows(nodes, aspect, width, height, text_line).layout() if nodes else Layout(0, 0, [], [])


def lay_across(nodes: Sequence[Node], aspect: float) -> Layout:
    """Place *nodes* in columns, on a plane as large as they need."""
    if not nodes:
        return Layout(0, 0, [], [])
    columns = _layers(nodes)
    links = _links(nodes, columns)
    last = len(nodes) - 1
    wide = {item: MAP_CELL + MAP_CELL_GROWS * number for number, column in enumerate(columns) for item in column}
    wide[last] = MAP_LAST

    def high(item: int) -> int:
        return LANE if item < 0 else round(wide[item] / aspect)

    middle = _straighten(columns, links, high, MAP_GAPS[1])
    top = min(y - high(item) / 2 for item, y in middle.items())
    middle = {item: y - top for item, y in middle.items()}
    starts, ends, x = [], [], 0.0
    for column in columns:
        starts.append(x)
        ends.append(x + max(wide[item] for item in column if item >= 0))
        x = ends[-1] + MAP_GAPS[0]
    level = {item: number for number, column in enumerate(columns) for item in column}
    boxes = [
        Box(ends[level[item]] - wide[item], middle[item] - high(item) / 2, wide[item], high(item))
        for item in range(len(nodes))
    ]
    lines = []
    for (source, target), items in links.items():
        inputs = nodes[target].inputs
        order = sorted(inputs, key=lambda other: middle[links[other, target][-2]])
        entry = (order.index(source) + 1) / (len(order) + 1) - 0.5
        points = [(ends[level[source]], middle[source])]
        for item in items[1:-1]:
            points += [(starts[level[item]], middle[item]), (ends[level[item]], middle[item])]
        points.append((boxes[target].x, middle[target] + entry * 0.5 * high(target)))
        lines.append(Line(source, target, inputs[0] == source, points))
    height = max(y + high(item) / 2 for item, y in middle.items())
    return Layout(round(ends[-1]), round(height), boxes, lines)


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


class _Rows:
    def __init__(
        self, nodes: Sequence[Node], aspect: float, width: float, height: float | None, text_line: int
    ) -> None:
        self.nodes, self.text_line = nodes, text_line
        self.rows = _layers(nodes)  # from the top
        self.aspect = aspect
        self.words = [text_line * (1 + len(sound_lines(node))) + 8 for node in nodes]
        self.text = [max((self.words[i] for i in row if i >= 0), default=0) for row in self.rows]
        most = max(sum(i >= 0 for i in row) for row in self.rows)
        cell = min(width / most - GAP, width / LAST_SCALE)
        if height is not None:
            fixed = sum(self.text) + ROW_GAP * (len(self.rows) - 1)
            cell = min(cell, (height - fixed) / (len(self.rows) - 1 + LAST_SCALE) * self.aspect)
        self.cell = int(min(max(cell, CELL_WIDTHS[0]), CELL_WIDTHS[1]))
        self.links = _links(nodes, self.rows)

    def width_of(self, item: int) -> int:
        """The width of a node, or of the lane of a line that passes a row."""
        return LANE if item < 0 else int(self.cell * LAST_SCALE) if item == len(self.nodes) - 1 else self.cell

    def layout(self) -> Layout:
        middle = self.place()
        left = min(x - self.width_of(item) / 2 for item, x in middle.items())
        right = max(x + self.width_of(item) / 2 for item, x in middle.items())
        middle = {item: x - left for item, x in middle.items()}
        tops: dict[int, float] = {}
        ends: dict[int, float] = {}  # of the row, words included
        y = 0.0
        for row, text in zip(self.rows, self.text):
            end = y + round(max(self.width_of(item) for item in row) / self.aspect) + text
            tops.update(dict.fromkeys(row, y))
            ends.update(dict.fromkeys(row, end))
            y = end + ROW_GAP
        boxes = []
        for item in range(len(self.nodes)):
            wide = self.width_of(item)
            boxes.append(Box(middle[item] - wide / 2, tops[item], wide, round(wide / self.aspect)))
        lines = []
        for (source, target), items in self.links.items():
            inputs = self.nodes[target].inputs
            # Lines go in side by side in the order they arrive, so that they do not cross.
            order = sorted(inputs, key=lambda other: middle[self.links[other, target][-2]])
            entry = (order.index(source) + 1) / (len(order) + 1) - 0.5
            points = [(middle[source], boxes[source].y + boxes[source].height + self.words[source])]
            points.append((middle[source], ends[source]))
            for item in items[1:-1]:
                points += [(middle[item], tops[item]), (middle[item], ends[item])]
            points.append((middle[target] + entry * 0.8 * self.width_of(target), tops[target]))
            lines.append(Line(source, target, inputs[0] == source, points))
        return Layout(round(right - left), round(y - ROW_GAP), boxes, lines)

    def place(self) -> dict[int, float]:
        """The middle of everything on each row, so that lines run as straight as they can."""
        return _straighten(self.rows, self.links, self.width_of, GAP)


def _straighten(
    rows: list[list[int]], links: dict[tuple[int, int], list[int]], width_of: Callable[[int], int], gap: float
) -> dict[int, float]:
    """The middle of every item along its row, which this also puts in order."""
    near: dict[int, list[int]] = {}
    for items in links.values():
        for a, b in zip(items, items[1:]):
            near.setdefault(a, []).append(b)
            near.setdefault(b, []).append(a)
    middle: dict[int, float] = {}
    for row in reversed(rows):  # the order: under each other from the end up
        row.sort(key=lambda item: _mean([middle[n] for n in near.get(item, ()) if n in middle]))
        _spread(row, middle, width_of, near, gap)
    for _ in range(12):
        for row in [*rows, *reversed(rows)]:
            _spread(row, middle, width_of, near, gap)
    return middle


def _layers(nodes: Sequence[Node]) -> list[list[int]]:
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


def _links(nodes: Sequence[Node], rows: list[list[int]]) -> dict[tuple[int, int], list[int]]:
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


def _spread(
    row: list[int],
    place: dict[int, float],
    width_of: Callable[[int], int],
    near: dict[int, list[int]],
    gap: float,
) -> None:
    """Put each item of *row* as close to its neighbours on other rows as the order and the widths allow."""
    offsets, x = [], 0.0
    for number, item in enumerate(row):
        if number:
            x += (width_of(row[number - 1]) + width_of(item)) / 2 + gap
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
