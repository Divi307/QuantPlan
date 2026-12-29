"""The work modules. Each one turns the measures of a drawing into materials. Pure Python, all in metres."""
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import get_args

from app.schemas import Assumptions, ExtractionResult, LabelDef, Labels, ModuleName, Norms

ALL_MODULES: tuple[ModuleName, ...] = get_args(ModuleName)

# Unrounded amounts. Cement is in m3 here, because it is rounded up to bags only once, for the whole bill.
Materials = Counter[str]


def _m(mm: float | None) -> float:
    return (mm or 0) / 1000


@dataclass
class Opening:
    kind: str
    width: float
    height: float
    count: int
    thickness: float  # of the wall it sits in


@dataclass
class Plan:
    """What was read, measured in metres. Dimensions run from centre to centre of the outer walls."""
    walls: list[tuple[float, float, float, bool]] = field(default_factory=list)  # length, height, thickness, external
    openings: list[Opening] = field(default_factory=list)
    slabs: list[tuple[float, float]] = field(default_factory=list)  # area, thickness
    columns: list[tuple[int, float]] = field(default_factory=list)  # count, volume of one
    rooms: int = 0
    electrical_points: int | None = None

    @property
    def external(self) -> float:
        return sum(length for length, _, _, outer in self.walls if outer)

    @property
    def internal(self) -> float:
        return sum(length for length, _, _, outer in self.walls if not outer)

    @property
    def length(self) -> float:
        return self.external + self.internal

    @property
    def gross_brickwork(self) -> float:
        return sum(length * height * thickness for length, height, thickness, _ in self.walls)

    @property
    def openings_volume(self) -> float:
        return sum(o.width * o.height * o.count * o.thickness for o in self.openings)

    @property
    def slab_area(self) -> float:
        return sum(area for area, _ in self.slabs)

    @property
    def inside(self) -> float:
        """Floor area between the walls."""
        walls = sum(length * thickness / (2 if outer else 1) for length, _, thickness, outer in self.walls)
        return max(0.0, self.slab_area - walls)

    @property
    def finish(self) -> float:
        """Both faces of all walls without the openings, and the ceiling."""
        faces = 2 * sum(length * height for length, height, _, _ in self.walls)
        return max(0.0, faces - 2 * sum(o.width * o.height * o.count for o in self.openings) + self.inside)


def measure(extraction: ExtractionResult, labels: Labels) -> Plan:
    """Rows whose tag is unknown or of the wrong type are left out."""
    def tag(label: str | None, *types: str) -> LabelDef | None:
        found = labels.get(label or "")
        return found if found and found.type in types else None

    plan = Plan(rooms=len(extraction.rooms), electrical_points=extraction.electrical_points)
    for wall in extraction.walls:
        if t := tag(wall.label, "wall"):
            plan.walls.append((_m(wall.length_mm), _m(t.height_mm), _m(t.thickness_mm), t.wall_kind != "internal"))
    thickest = max((thickness for _, _, thickness, _ in plan.walls), default=0.0)
    for o in extraction.openings:
        if t := tag(o.label, "door", "window"):
            wall = tag(o.wall, "wall")
            thickness = _m(wall.thickness_mm) if wall and wall.thickness_mm else thickest
            plan.openings.append(Opening(t.type, _m(t.width_mm), _m(t.height_mm), o.count, thickness))
    for slab in extraction.slabs:
        if t := tag(slab.label, "slab"):  # a written area is used only when length or width is missing
            sides = slab.length_mm and slab.width_mm
            plan.slabs.append((_m(slab.length_mm) * _m(slab.width_mm) if sides else slab.area_m2 or 0.0,
                               _m(t.thickness_mm)))
    for column in extraction.columns:
        if t := tag(column.label, "column"):
            plan.columns.append((column.count, _m(t.width_mm) * _m(t.thickness_mm) * _m(t.height_mm)))
    return plan


@dataclass
class Work:
    """The result of one module. `details` are the measures to show, by name."""
    measure: float
    unit: str
    materials: Materials
    details: dict[str, float] = field(default_factory=dict)


def _mix(volume: float, dry_factor: float, ratio: list[float], *names: str) -> Materials:
    return Counter({name: volume * dry_factor * part / sum(ratio) for name, part in zip(names, ratio)})


def _mortar(volume: float, n: Norms) -> Materials:
    return _mix(volume, n.dry_volume_factor_mortar, n.mortar_cement_sand_ratio, "cement", "sand")


def _bricks(volume: float, n: Norms) -> Materials:
    return Counter({"bricks": volume * n.bricks_per_m3}) + _mortar(volume * n.mortar_m3_per_m3_brickwork, n)


def _rcc(volume: float, steel_per_m3: float, n: Norms) -> Materials:
    return Counter({"steel": volume * steel_per_m3}) + _mix(
        volume, n.dry_volume_factor_concrete, n.concrete_mix_ratio, "cement", "sand", "aggregate")


def _lean(volume: float, n: Norms) -> Materials:
    return _mix(volume, n.dry_volume_factor_concrete, n.lean_concrete_mix_ratio, "cement", "sand", "aggregate")


def _lintel_volume(p: Plan, a: Assumptions) -> float:
    return sum((o.width + 2 * _m(a.lintel_bearing_mm)) * o.thickness * _m(a.lintel_depth_mm) * o.count
               for o in p.openings)


def _column_volume(p: Plan) -> float:
    return sum(count * volume for count, volume in p.columns)


def brickwork(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    gross = p.gross_brickwork
    openings = min(gross, p.openings_volume)
    concrete = 0.0  # inside the walls, so there are no bricks there
    if "lintel" in used:
        concrete += _lintel_volume(p, a)
    if "roof_beam" in used:
        concrete += sum(length * thickness for length, _, thickness, _ in p.walls) * _m(a.roof_beam_depth_mm)
    if "column" in used:
        concrete += _column_volume(p)
    net = max(0.0, gross - openings - concrete)
    details = {"brickwork_gross_m3": gross, "openings_deducted_m3": openings}
    if concrete:
        details["concrete_in_walls_m3"] = gross - openings - net
    return Work(net, "m3", _bricks(net, n), {**details, "brickwork_m3": net})


def slab(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    volume = sum(area * thickness for area, thickness in p.slabs)
    return Work(volume, "m3", _rcc(volume, n.steel_kg_per_m3_slab, n),
                {"slab_area_m2": p.slab_area, "slab_concrete_m3": volume})


def doors_windows(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    counts: Materials = Counter()
    for o in p.openings:
        counts[f"{o.kind}s"] += o.count
    return Work(counts.total(), "nos", counts)


def column(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    volume = _column_volume(p)
    footings = sum(count for count, _ in p.columns) * _m(a.column_footing_side_mm) ** 2 * _m(a.column_footing_thickness_mm)
    return Work(volume + footings, "m3",
                _rcc(volume, n.steel_kg_per_m3_column, n) + _rcc(footings, n.steel_kg_per_m3_column_footing, n),
                {"column_m3": volume, "column_footing_m3": footings})


def foundation(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    footing = _m(a.footing_thickness_mm) * (p.external * _m(a.footing_width_external_mm)
                                            + p.internal * _m(a.footing_width_internal_mm))
    height = max(0.0, _m(a.foundation_depth_mm - a.footing_thickness_mm + a.plinth_height_mm - a.plinth_beam_depth_mm))
    wall = height * (p.external * _m(a.foundation_wall_external_mm) + p.internal * _m(a.foundation_wall_internal_mm))
    return Work(footing + wall, "m3", _lean(footing, n) + _bricks(wall, n),
                {"footing_m3": footing, "foundation_wall_m3": wall})


def plinth_beam(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    volume = p.length * _m(a.plinth_beam_width_mm) * _m(a.plinth_beam_depth_mm)
    return Work(volume, "m3", _rcc(volume, n.steel_kg_per_m3_plinth_beam, n), {"plinth_beam_m3": volume})


def ground_floor(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    filling = p.inside * max(0.0, _m(a.plinth_height_mm - a.floor_concrete_mm))
    concrete = p.inside * _m(a.floor_concrete_mm)
    return Work(filling + concrete, "m3", Counter({"filling": filling}) + _lean(concrete, n),
                {"filling_m3": filling, "floor_concrete_m3": concrete})


def lintel(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    volume = _lintel_volume(p, a)
    return Work(volume, "m3", _rcc(volume, n.steel_kg_per_m3_lintel, n), {"lintel_m3": volume})


def roof_beam(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    volume = p.length * _m(a.roof_beam_width_mm) * _m(a.roof_beam_depth_mm)
    return Work(volume, "m3", _rcc(volume, n.steel_kg_per_m3_roof_beam, n), {"roof_beam_m3": volume})


def plaster(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    return Work(p.finish, "m2", _mortar(p.finish * _m(a.plaster_mm), n), {"finish_area_m2": p.finish})


def floor_tiles(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    doors = sum(o.width * o.count for o in p.openings if o.kind == "door")
    skirting = max(0.0, p.external + 2 * p.internal - 2 * doors) * _m(a.skirting_height_mm)
    area = p.inside + skirting
    return Work(area, "m2",
                Counter({"tiles": area * (1 + a.tile_wastage_percent / 100)}) + _mortar(p.inside * _m(a.tile_bedding_mm), n),
                {"inside_area_m2": p.inside, "floor_tiles_m2": area})


def wall_finish(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    if a.wall_finish == "none":
        return Work(0.0, "m2", Counter())
    return Work(p.finish, "m2", Counter({a.wall_finish: p.finish}), {"finish_area_m2": p.finish})


def wiring(p: Plan, a: Assumptions, n: Norms, used: set[str]) -> Work:
    rooms = p.rooms or sum(1 for *_, outer in p.walls if not outer) + 1
    points = p.electrical_points or rooms * a.points_per_room  # 0 symbols: they are not on this drawing
    conduit = points * a.wire_run_m
    return Work(points, "points", Counter({"wire": conduit * a.wires_per_point, "conduit": conduit, "points": points,
                                           "boards": 1}))


# In the order of ModuleName, with the group in the bill.
MODULES: dict[ModuleName, tuple[str, Callable[[Plan, Assumptions, Norms, set[str]], Work]]] = {
    "brickwork": ("Structure", brickwork),
    "slab": ("Structure", slab),
    "doors_windows": ("Doors and windows", doors_windows),
    "column": ("Structure", column),
    "foundation": ("Structure", foundation),
    "plinth_beam": ("Structure", plinth_beam),
    "ground_floor": ("Structure", ground_floor),
    "lintel": ("Structure", lintel),
    "roof_beam": ("Structure", roof_beam),
    "plaster": ("Finishes", plaster),
    "floor_tiles": ("Finishes", floor_tiles),
    "wall_finish": ("Finishes", wall_finish),
    "wiring": ("Electrical", wiring),
}
