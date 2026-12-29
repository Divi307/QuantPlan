import json

import pytest

from app.calc import compute_boq
from app.config import DEFAULTS_DIR
from app.schemas import ExtractionResult, LabelDef, Rates

RATES = Rates(**json.loads((DEFAULTS_DIR / "rates.json").read_text()))
LABELS = {
    "W1": LabelDef(type="wall", wall_kind="external", material="brick", thickness_mm=230, height_mm=3000),
    "W2": LabelDef(type="wall", wall_kind="internal", material="brick", thickness_mm=115, height_mm=3000),
    "D1": LabelDef(type="door", width_mm=900, height_mm=2100),
    "D2": LabelDef(type="door", width_mm=750, height_mm=2100),
    "WN1": LabelDef(type="window", width_mm=1200, height_mm=1200),
    "S1": LabelDef(type="slab", thickness_mm=125),
}
BASE_WALLS = [("W1", 5000), ("W1", 4000), ("W2", 3000)]
SLAB = {"label": "S1", "length_mm": 5000, "width_mm": 4000}


def boq(walls=(), openings=(), slabs=()):
    ex = ExtractionResult(
        walls=[{"label": l, "length_mm": n} for l, n in walls],
        openings=[{"label": l, "count": n} for l, n in openings],
        slabs=list(slabs),
    )
    return compute_boq(ex, LABELS, RATES)


def qty(result):
    return {i.item: i.qty for i in result.items}


def test_walls_only():
    r = boq(BASE_WALLS)
    assert r.breakdown["brickwork_gross_m3"] == r.breakdown["brickwork_m3"] == 7.245
    assert qty(r) == {"Bricks": 3623, "Cement": 10, "Sand": 2.065}


def test_openings_deduction():
    r = boq(BASE_WALLS, [("D1", 2), ("WN1", 1)])
    assert r.breakdown["openings_deducted_m3"] == pytest.approx(1.2006, abs=0.001)
    assert r.breakdown["brickwork_m3"] == pytest.approx(6.044, abs=0.001)
    q = qty(r)
    assert (q["Bricks"], q["Doors"], q["Windows"]) == (3023, 2, 1)


def test_wall_volume_never_negative():
    r = boq([("W2", 1000)], [("D1", 10)])
    assert r.breakdown["brickwork_m3"] == 0
    assert r.breakdown["openings_deducted_m3"] == 0.345
    assert "Bricks" not in qty(r)


def test_slab():
    r = boq(slabs=[SLAB])
    assert r.breakdown["slab_area_m2"] == 20
    assert r.breakdown["slab_concrete_m3"] == 2.5
    assert qty(r) == {"Cement": 21, "Sand": 1.05, "Aggregate": 2.1, "Steel": 200}


def test_slab_uses_area_only_when_dimensions_missing():
    assert boq(slabs=[{**SLAB, "area_m2": 999}]).breakdown["slab_area_m2"] == 20
    only_length = {"label": "S1", "length_mm": 5000, "area_m2": 30}
    assert boq(slabs=[only_length]).breakdown["slab_area_m2"] == 30


def test_full_boq_total():
    r = boq(BASE_WALLS, [("D1", 2), ("WN1", 1)], [SLAB])
    assert [(i.item, i.unit) for i in r.items] == [
        ("Bricks", "nos"), ("Cement", "bags"), ("Sand", "m3"), ("Aggregate", "m3"),
        ("Steel", "kg"), ("Doors", "nos"), ("Windows", "nos")]
    assert qty(r)["Cement"] == 29
    assert qty(r)["Sand"] == 2.773
    assert r.total_cost == 74135.40


def test_unknown_labels_are_ignored():
    r = boq([("X9", 5000)], [("W1", 2)])
    assert r.items == []
    assert r.total_cost == 0
