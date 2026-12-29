"""Draw sample floor plans and write the matching truth files from the same data."""
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_DIR = Path(__file__).resolve().parents[1] / "samples"

PLANS = {
    "plan_v1": {
        "title": "FLOOR PLAN - REV 1",
        "rooms": 2,
        "unit": "mm",
        "walls": [
            (0, 0, 9000, 0, "W1", -1, 1),         # top
            (0, 6000, 9000, 6000, "W1", 1, -1),   # bottom
            (0, 0, 0, 6000, "W1", -1, 1),         # left
            (9000, 0, 9000, 6000, "W1", 1, -1),   # right
            (5000, 0, 5000, 6000, "W2", 1, -1),   # partition
        ],
        "openings": [(1, 0.3, "D1"), (4, 0.5, "D2"), (0, 0.25, "WN1"), (0, 0.75, "WN1"), (3, 0.5, "WN1")],
        "slab": ("S1", 9000, 6000),
    },
    "plan_v2": {  # v1 + a 3000 mm room added on the east side
        "title": "FLOOR PLAN - REV 2",
        "rooms": 3,
        "unit": "mm",
        "walls": [
            (0, 0, 9000, 0, "W1", -1, 1),
            (9000, 0, 12000, 0, "W1", -1, 1),
            (0, 6000, 9000, 6000, "W1", 1, -1),
            (9000, 6000, 12000, 6000, "W1", 1, -1),
            (0, 0, 0, 6000, "W1", -1, 1),
            (12000, 0, 12000, 6000, "W1", 1, -1),
            (5000, 0, 5000, 6000, "W2", 1, -1),
            (9000, 0, 9000, 6000, "W2", 1, -1),
        ],
        "openings": [(2, 0.3, "D1"), (6, 0.5, "D2"), (7, 0.5, "D2"),
                     (0, 0.25, "WN1"), (0, 0.75, "WN1"), (1, 0.5, "WN1"), (5, 0.5, "WN1")],
        "slab": ("S1", 12000, 6000),
    },
    "plan_v3": {  # three rooms, split top wall, an L-shaped internal wall
        "title": "FLOOR PLAN - 3 ROOM",
        "rooms": 3,
        "unit": "mm",
        "walls": [
            (0, 0, 4500, 0, "W1", -1, 1),
            (4500, 0, 10500, 0, "W1", -1, 1),
            (0, 7500, 10500, 7500, "W1", 1, -1),
            (0, 0, 0, 7500, "W1", -1, 1),
            (10500, 0, 10500, 7500, "W1", 1, -1),
            (4500, 0, 4500, 7500, "W2", 1, -1),
            (4500, 3500, 10500, 3500, "W2", 1, -1),
        ],
        "openings": [(2, 0.2, "D1"), (3, 0.7, "D1"), (5, 0.3, "D2"), (6, 0.6, "D2"),
                     (0, 0.5, "WN1"), (1, 0.5, "WN1"), (4, 0.25, "WN1"), (4, 0.75, "WN1")],
        "slab": ("S1", 10500, 7500),
    },
    "plan_v4": {  # dimensions written in metres, to test unit conversion
        "title": "FLOOR PLAN - METRIC (M)",
        "rooms": 2,
        "unit": "m",
        "walls": [
            (0, 0, 8400, 0, "W1", -1, 1),
            (0, 5600, 8400, 5600, "W1", 1, -1),
            (0, 0, 0, 5600, "W1", -1, 1),
            (8400, 0, 8400, 5600, "W1", 1, -1),
            (3600, 0, 3600, 5600, "W2", 1, -1),
        ],
        "openings": [(1, 0.6, "D1"), (4, 0.4, "D2"), (0, 0.7, "WN1"), (2, 0.5, "WN1")],
        "slab": ("S1", 8400, 5600),
    },
}

PX_PER_MM = 0.12
MARGIN_MM = 1400
WALL_THICKNESS_MM = {"W1": 230, "W2": 115}
OPENING_WIDTH_MM = {"D1": 900, "D2": 750, "WN1": 1200}
DIMENSION_OFFSET_MM = 520
WALL_TAG_OFFSET_MM = 380
LABEL_TYPES = {
    "W1": {"type": "wall", "wall_kind": "external"},
    "W2": {"type": "wall", "wall_kind": "internal"},
    "D1": {"type": "door"},
    "D2": {"type": "door"},
    "WN1": {"type": "window"},
    "S1": {"type": "slab"},
}
SCANS = {"plan_v1": 2.0, "plan_v3": -2.5}  # plan -> rotation in degrees


def length_of(wall) -> int:
    x1, y1, x2, y2 = wall[:4]
    return abs(x2 - x1) + abs(y2 - y1)


class Plan:
    """One drawing. Points along a wall are (distance from its start, distance to its side)."""

    def __init__(self, spec: dict):
        self.spec = spec
        self.walls = spec["walls"]
        width = max(w[2] for w in self.walls) + 2 * MARGIN_MM
        height = max(w[3] for w in self.walls) + 2 * MARGIN_MM
        self.image = Image.new("RGB", (round(width * PX_PER_MM), round(height * PX_PER_MM)), "white")
        self.draw = ImageDraw.Draw(self.image)

    def px(self, wall, along: float, across: float = 0) -> tuple[float, float]:
        x1, y1, x2, _ = wall[:4]
        x, y = (x1 + along, y1 + across) if x2 != x1 else (x1 + across, y1 + along)
        return (x + MARGIN_MM) * PX_PER_MM, (y + MARGIN_MM) * PX_PER_MM

    def band(self, wall, start: float, end: float, half: float, fill: str) -> None:
        a, b = self.px(wall, start, -half), self.px(wall, end, half)
        self.draw.rectangle((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), fill=fill)

    def text(self, centre, text: str, size: int, vertical=False, box=False) -> None:
        font = ImageFont.load_default(size)
        left, top, right, bottom = font.getbbox(text)
        pad = 5
        label = Image.new("RGB", (int(right - left) + 2 * pad, int(bottom - top) + 2 * pad), "white")
        pen = ImageDraw.Draw(label)
        pen.text((pad - left, pad - top), text, fill="black", font=font)
        if box:
            pen.rectangle((0, 0, label.width - 1, label.height - 1), outline="black", width=2)
        if vertical:
            label = label.rotate(90, expand=True)
        self.image.paste(label, (round(centre[0] - label.width / 2), round(centre[1] - label.height / 2)))

    def openings_on(self, index: int) -> list[float]:
        return [pos * length_of(self.walls[index]) for i, pos, _ in self.spec["openings"] if i == index]

    def crossings(self, wall) -> list[float]:
        """Where other walls touch this one, as distances along it (its ends included)."""
        x1, y1, x2, y2 = wall[:4]
        horizontal = y1 == y2
        found = [0, length_of(wall)]
        for o in self.walls:
            if (o[1] == o[3]) == horizontal:
                continue
            at, line = (o[0] - x1, y1) if horizontal else (o[1] - y1, x1)
            low, high = (o[1], o[3]) if horizontal else (o[0], o[2])
            if 0 < at < length_of(wall) and low <= line <= high:
                found.append(at)
        return found

    def free_spot(self, wall, avoid: list[float]) -> float:
        """The point along the wall that is furthest from everything in `avoid`; the middle if equal."""
        length = length_of(wall)
        spots = [length * i / 20 for i in range(3, 18)]
        return max(spots, key=lambda s: (round(min(abs(s - a) for a in avoid)), -abs(s - length / 2)))

    def dimension_text(self, mm: int) -> str:
        return f"{mm / 1000:.2f} m" if self.spec["unit"] == "m" else str(mm)

    def draw_wall(self, wall) -> None:
        half = WALL_THICKNESS_MM[wall[4]] / 2
        self.band(wall, -half, length_of(wall) + half, half, "black")

    def draw_dimension(self, wall) -> None:
        length, across = length_of(wall), wall[5] * DIMENSION_OFFSET_MM
        self.draw.line((self.px(wall, 0, across), self.px(wall, length, across)), fill="black", width=1)
        for end in (0, length):
            a = self.px(wall, end - 70, across - 70)
            b = self.px(wall, end + 70, across + 70)
            self.draw.line((a, b), fill="black", width=2)
            self.draw.line((self.px(wall, end, across - 110), self.px(wall, end, across + 110)), fill="black", width=1)
        inside = [c for c in self.crossings(wall) if 0 < c < length]
        near_middle = any(abs(c - length / 2) < 500 for c in inside)
        spot = self.free_spot(wall, self.crossings(wall)) if near_middle and wall[4] == "W2" else length / 2
        self.text(self.px(wall, spot, across), self.dimension_text(length), 22, vertical=wall[0] == wall[2])

    def draw_wall_tag(self, index: int) -> None:
        wall = self.walls[index]
        spot = self.free_spot(wall, self.crossings(wall) + self.openings_on(index))
        self.text(self.px(wall, spot, wall[6] * WALL_TAG_OFFSET_MM), wall[4], 20, box=True)

    def draw_opening(self, index: int, position: float, tag: str) -> None:
        wall = self.walls[index]
        side, width = wall[6], OPENING_WIDTH_MM[tag]
        centre = position * length_of(wall)
        start, end = centre - width / 2, centre + width / 2
        half = WALL_THICKNESS_MM[wall[4]] / 2
        self.band(wall, start, end, half + 20, "white")
        if tag.startswith("WN"):
            for across in (-half, 0, half):
                self.draw.line((self.px(wall, start, across), self.px(wall, end, across)), fill="black", width=1)
            self.text(self.px(wall, centre, side * WALL_TAG_OFFSET_MM), tag, 20, box=True)
            return
        # Door: the open leaf, and the arc it swings through to the other jamb
        self.draw.line((self.px(wall, start), self.px(wall, start, side * width)), fill="black", width=3)
        arc = [self.px(wall, start + width * math.sin(a), side * width * math.cos(a))
               for a in (math.pi / 2 * i / 24 for i in range(25))]
        self.draw.line(arc, fill="black", width=1)
        self.text(self.px(wall, centre, side * (width + 300)), tag, 20, box=True)

    def render(self) -> Image.Image:
        for wall in self.walls:
            self.draw_wall(wall)
        for opening in self.spec["openings"]:
            self.draw_opening(*opening)
        for index, wall in enumerate(self.walls):
            self.draw_dimension(wall)
            self.draw_wall_tag(index)
        middle = self.image.width / 2
        unit = "METRES" if self.spec["unit"] == "m" else "MM"
        self.text((middle, 28), f"{self.spec['title']}  (ALL DIMENSIONS IN {unit})", 26)
        tag, length, width = self.spec["slab"]
        note = f"SLAB {tag}: {self.dimension_text(length)} x {self.dimension_text(width)}"
        self.text((middle, self.image.height - 32), note, 24)
        return self.image


def truth_of(spec: dict, kind: str) -> dict:
    lengths: dict[str, int] = defaultdict(int)
    for wall in spec["walls"]:
        lengths[wall[4]] += length_of(wall)
    tag, length, width = spec["slab"]
    openings = Counter(o[2] for o in spec["openings"])
    return {
        "kind": kind,
        "wall_segments": [{"label": w[4], "length_mm": length_of(w)} for w in spec["walls"]],
        "wall_length_mm_per_label": dict(lengths),
        "opening_counts": dict(openings),
        "slabs": [{"label": tag, "length_mm": length, "width_mm": width}],
        "rooms": spec["rooms"],
        "columns": 0,
        "label_types": {t: LABEL_TYPES[t] for t in (*lengths, *openings, tag)},
    }


def make_scan(image: Image.Image, degrees: float) -> Image.Image:
    """Make a clean drawing look like a poor phone photo of a print."""
    grey = image.convert("L").rotate(degrees, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC)
    grey = grey.resize((round(grey.width * 0.8), round(grey.height * 0.8)), Image.Resampling.LANCZOS)
    pixels = np.asarray(grey.filter(ImageFilter.GaussianBlur(0.9)), dtype=float)
    noise = np.random.default_rng(42).normal(0, 7, pixels.shape)
    return Image.fromarray(np.clip(70 + pixels * 0.62 + noise, 0, 255).astype("uint8"))


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)

    def write_truth(name: str, spec: dict, kind: str) -> None:
        (OUT_DIR / f"{name}.truth.json").write_text(json.dumps(truth_of(spec, kind), indent=2), encoding="utf-8")

    for name, spec in PLANS.items():
        image = Plan(spec).render()
        image.save(OUT_DIR / f"{name}.png")
        write_truth(name, spec, "cad")
        if name in SCANS:
            make_scan(image, SCANS[name]).save(OUT_DIR / f"{name}_scan.jpg", quality=55)
            write_truth(f"{name}_scan", spec, "scan")
    print(f"Wrote {len(list(OUT_DIR.glob('*.truth.json')))} samples to {OUT_DIR}")


if __name__ == "__main__":
    main()
