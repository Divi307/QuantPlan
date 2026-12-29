"""Quantities and cost. Pure Python: no Gemma, no API calls."""
import json
import math
from collections import Counter

from app.config import DEFAULTS_DIR
from app.modules import ALL_MODULES, MODULES, Materials, measure
from app.schemas import Assumptions, Boq, BoqItem, ExtractionResult, Labels, ModuleName, Norms, Rates, WorkItem


def _load(name: str) -> dict:
    return json.loads((DEFAULTS_DIR / name).read_text(encoding="utf-8"))


NORMS = Norms(**_load("norms.json"))
ASSUMPTIONS = Assumptions(**_load("assumptions.json"))
BASIC_MODULES: tuple[ModuleName, ...] = ("brickwork", "slab", "doors_windows")
WASTED = ("bricks", "cement", "sand", "aggregate", "steel", "filling")


def _ceil(x: float) -> int:
    """Round up, ignoring float noise so it can't add a brick."""
    return math.ceil(round(x, 6))


def _digits(n: int):
    return lambda x: round(x, n)


# The lines of the bill: material, name, unit, rounding, rate.
LINES = [
    ("bricks", "Bricks", "nos", _ceil, "brick_per_nos"),
    ("cement", "Cement", "bags", _ceil, "cement_per_bag"),
    ("sand", "Sand", "m3", _digits(3), "sand_per_m3"),
    ("aggregate", "Aggregate", "m3", _digits(3), "aggregate_per_m3"),
    ("steel", "Steel", "kg", _digits(2), "steel_per_kg"),
    ("doors", "Doors", "nos", _ceil, "door_per_nos"),
    ("windows", "Windows", "nos", _ceil, "window_per_nos"),
    ("filling", "Filling", "m3", _digits(3), "filling_per_m3"),
    ("tiles", "Floor tiles", "m2", _digits(2), "tile_per_m2"),
    ("paint", "Putty and paint", "m2", _digits(2), "paint_per_m2"),
    ("whitewash", "Whitewash", "m2", _digits(2), "whitewash_per_m2"),
    ("wire", "Electric wire", "m", _digits(2), "wire_per_m"),
    ("conduit", "Conduit", "m", _digits(2), "conduit_per_m"),
    ("points", "Switches and boxes", "points", _ceil, "point_fittings_per_nos"),
    ("boards", "Distribution board", "nos", _ceil, "distribution_board_per_nos"),
]


def compute_boq(extraction: ExtractionResult, labels: Labels, rates: Rates, norms: Norms = NORMS,
                modules: list[ModuleName] | None = None, assumptions: Assumptions | None = None) -> Boq:
    """The bill of the chosen modules. Without a choice: brickwork, slab, doors and windows, and no wastage."""
    sizes = assumptions or ASSUMPTIONS
    used = set(BASIC_MODULES if modules is None else modules)
    waste = 1.0 if modules is None else 1 + sizes.wastage_percent / 100
    plan = measure(extraction, labels)

    def bought(materials: Materials) -> Materials:
        """With wastage, and cement in bags; not rounded."""
        amounts = Counter({m: x * waste if m in WASTED else x for m, x in materials.items()})
        amounts["cement"] /= norms.cement_bag_m3
        return amounts

    total: Materials = Counter()
    works: list[WorkItem] = []
    breakdown: dict[str, float] = {}
    for name in ALL_MODULES:
        if name not in used:
            continue
        group, module = MODULES[name]
        work = module(plan, sizes, norms, used)
        total.update(work.materials)
        breakdown |= {key: round(value, 3) for key, value in work.details.items()}
        amounts = bought(work.materials)
        works.append(WorkItem(module=name, group=group, measure=round(work.measure, 3), unit=work.unit,
                              amount=round(sum(amounts[m] * getattr(rates, rate) for m, _, _, _, rate in LINES), 2)))

    amounts = bought(total)
    items = []
    for material, name, unit, rounded, rate_name in LINES:
        qty, rate = rounded(amounts[material]), getattr(rates, rate_name)
        if qty:
            items.append(BoqItem(item=name, unit=unit, qty=qty, rate=rate, amount=round(qty * rate, 2)))
    return Boq(items=items, works=works, breakdown=breakdown, total_cost=round(sum(i.amount for i in items), 2))
