"""Quantities and cost. Pure Python: no Gemma, no API calls."""
import json
import math

from app.config import DEFAULTS_DIR
from app.schemas import Boq, BoqItem, ExtractionResult, LabelDef, Labels, Norms, Rates

NORMS = Norms(**json.loads((DEFAULTS_DIR / "norms.json").read_text(encoding="utf-8")))


def _m(mm: float | None) -> float:
    return (mm or 0) / 1000


def _ceil(x: float) -> int:
    """Round up, ignoring float noise so it can't add a brick."""
    return math.ceil(round(x, 6))


def compute_boq(extraction: ExtractionResult, labels: Labels, rates: Rates, norms: Norms = NORMS) -> Boq:
    def tag(label: str, *types: str) -> LabelDef | None:
        found = labels.get(label)
        return found if found and found.type in types else None

    # Walls
    gross = 0.0
    thickest = 0.0
    for wall in extraction.walls:
        if t := tag(wall.label, "wall"):
            gross += _m(wall.length_mm) * _m(t.height_mm) * _m(t.thickness_mm)
            thickest = max(thickest, _m(t.thickness_mm))

    # Openings are deducted at the thickest wall type used in the project
    opening_area = 0.0
    counts = {"door": 0, "window": 0}
    for opening in extraction.openings:
        if t := tag(opening.label, "door", "window"):
            opening_area += _m(t.width_mm) * _m(t.height_mm) * opening.count
            counts[t.type] += opening.count
    net = max(0.0, gross - opening_area * thickest)

    # Slabs: a written area is used only when length or width is missing
    slab_area = 0.0
    slab_volume = 0.0
    for slab in extraction.slabs:
        if t := tag(slab.label, "slab"):
            if slab.length_mm and slab.width_mm:
                area = _m(slab.length_mm) * _m(slab.width_mm)
            else:
                area = slab.area_m2 or 0.0
            slab_area += area
            slab_volume += area * _m(t.thickness_mm)

    # Materials
    mortar = net * norms.mortar_m3_per_m3_brickwork * norms.dry_volume_factor_mortar
    m_cement, m_sand = (mortar * part / sum(norms.mortar_cement_sand_ratio)
                        for part in norms.mortar_cement_sand_ratio)
    concrete = slab_volume * norms.dry_volume_factor_concrete
    c_cement, c_sand, c_aggregate = (concrete * part / sum(norms.concrete_mix_ratio)
                                     for part in norms.concrete_mix_ratio)

    lines = [
        ("Bricks", "nos", _ceil(net * norms.bricks_per_m3), rates.brick_per_nos),
        ("Cement", "bags", _ceil((m_cement + c_cement) / norms.cement_bag_m3), rates.cement_per_bag),
        ("Sand", "m3", round(m_sand + c_sand, 3), rates.sand_per_m3),
        ("Aggregate", "m3", round(c_aggregate, 3), rates.aggregate_per_m3),
        ("Steel", "kg", round(slab_volume * norms.steel_kg_per_m3_slab, 2), rates.steel_per_kg),
        ("Doors", "nos", counts["door"], rates.door_per_nos),
        ("Windows", "nos", counts["window"], rates.window_per_nos),
    ]
    items = [BoqItem(item=item, unit=unit, qty=qty, rate=rate, amount=round(qty * rate, 2))
             for item, unit, qty, rate in lines if qty]
    return Boq(
        items=items,
        breakdown={
            "brickwork_gross_m3": round(gross, 3),
            "openings_deducted_m3": round(gross - net, 3),
            "brickwork_m3": round(net, 3),
            "slab_area_m2": round(slab_area, 3),
            "slab_concrete_m3": round(slab_volume, 3),
        },
        total_cost=round(sum(i.amount for i in items), 2),
    )
