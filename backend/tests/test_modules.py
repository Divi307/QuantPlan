"""The numbers come from update.md, Task 16: a separate reference calculation. Never adjust them."""
import json

import pytest

from app.calc import ASSUMPTIONS, compute_boq
from app.config import BACKEND_DIR, DEFAULTS_DIR
from app.labels import resolve_labels
from app.modules import ALL_MODULES
from app.schemas import ExtractionResult, LabelDef, Rates

RATES = Rates(**json.loads((DEFAULTS_DIR / "rates.json").read_text()))
LABELS = {
    "W1": LabelDef(type="wall", wall_kind="external", material="brick", thickness_mm=230, height_mm=3000),
    "W2": LabelDef(type="wall", wall_kind="internal", material="brick", thickness_mm=115, height_mm=3000),
    "D1": LabelDef(type="door", width_mm=900, height_mm=2100),
    "D2": LabelDef(type="door", width_mm=750, height_mm=2100),
    "WN1": LabelDef(type="window", width_mm=1200, height_mm=1200),
    "S1": LabelDef(type="slab", thickness_mm=125),
    "C1": LabelDef(type="column", width_mm=230, thickness_mm=300, height_mm=3000),
}
ALL = [m for m in ALL_MODULES if m != "column"]


def house(**over):
    return ExtractionResult.model_validate({
        "walls": [{"label": l, "length_mm": n} for l, n in
                  [("W1", 5000), ("W1", 5000), ("W1", 4000), ("W1", 4000), ("W2", 4000)]],
        "openings": [{"label": "D1", "count": 1, "wall": "W1"}, {"label": "D2", "count": 1, "wall": "W2"},
                     {"label": "WN1", "count": 2, "wall": "W1"}],
        "slabs": [{"label": "S1", "length_mm": 5000, "width_mm": 4000}],
        "rooms": [{"name": "Hall"}, {"name": "Bedroom"}],
    } | over)


def boq(reading=None, modules=ALL, **assumed):
    return compute_boq(reading or house(), LABELS, RATES, modules=modules,
                       assumptions=ASSUMPTIONS.model_copy(update=assumed))


def qty(result):
    return {i.item: i.qty for i in result.items}


def measure(result, module):
    return next(w.measure for w in result.works if w.module == module)


def test_small_house_measures():
    r = boq()
    b = r.breakdown
    expected = {
        "inside_area_m2": 17.47, "finish_area_m2": 136.78, "brickwork_m3": 10.979, "footing_m3": 2.79,
        "foundation_wall_m3": 8.12, "plinth_beam_m3": 1.012, "filling_m3": 6.114, "floor_concrete_m3": 1.747,
        "lintel_m3": 0.163, "roof_beam_m3": 1.518, "floor_tiles_m2": 19.74,
    }
    assert {k: b[k] for k in expected} == pytest.approx(expected, abs=0.0011)
    assert [w.module for w in r.works] == ALL
    assert measure(r, "plaster") == measure(r, "wall_finish") == pytest.approx(136.78)


def test_small_house_materials():
    r = boq()
    assert qty(r) == {
        "Bricks": 10027, "Cement": 100, "Sand": 12.75, "Aggregate": 9.095, "Steel": 521.22, "Doors": 2, "Windows": 2,
        "Filling": 6.42, "Floor tiles": 21.32, "Putty and paint": 136.78, "Electric wire": 288, "Conduit": 96,
        "Switches and boxes": 12, "Distribution board": 1}
    assert r.total_cost == 248134.10


def sample(name):
    truth = json.loads((BACKEND_DIR / "samples" / f"{name}.truth.json").read_text())
    reading = ExtractionResult(
        labels=truth["label_types"], walls=truth["wall_segments"], slabs=truth["slabs"],
        openings=[{"label": t, "count": n, "wall": "W2" if t == "D2" else "W1"}
                  for t, n in truth["opening_counts"].items()],
        rooms=[{}] * {"plan_v1": 2, "plan_v2": 3, "plan_v3": 3, "plan_v4": 2}[name])
    return reading, resolve_labels(reading)


@pytest.mark.parametrize("name, today, full, whitewash", [
    ("plan_v1", 204231.40, 451035.00, 437803.02),
    ("plan_v2", 266226.00, 593384.20, 575808.34),
    ("plan_v3", 281556.30, 623218.95, 605017.69),
    ("plan_v4", 183928.40, 410820.90, 398553.52),
])
def test_sample_drawings(name, today, full, whitewash):
    reading, labels = sample(name)
    bare = reading.model_copy(update={"openings": [o.model_copy(update={"wall": None}) for o in reading.openings]})
    white = ASSUMPTIONS.model_copy(update={"wall_finish": "whitewash"})
    assert compute_boq(bare, labels, RATES).total_cost == today
    assert compute_boq(reading, labels, RATES, modules=ALL).total_cost == full
    assert compute_boq(reading, labels, RATES, modules=ALL, assumptions=white).total_cost == whitewash


def test_materials_of_plan_v3():
    reading, labels = sample("plan_v3")
    assert qty(compute_boq(reading, labels, RATES, modules=ALL)) == {
        "Bricks": 21574, "Cement": 276, "Sand": 33.071, "Aggregate": 27.31, "Steel": 1524.13, "Doors": 4, "Windows": 4,
        "Filling": 26.849, "Floor tiles": 84.93, "Putty and paint": 343.42, "Electric wire": 432, "Conduit": 144,
        "Switches and boxes": 18, "Distribution board": 1}


def test_one_more_window():
    more = house(openings=[*house().model_dump()["openings"], {"label": "WN1", "count": 1, "wall": "W1"}])
    before, after = qty(boq()), qty(boq(more))
    assert after["Bricks"] < before["Bricks"]
    assert after["Windows"] == before["Windows"] + 1


def test_longer_wall():
    walls = house().model_dump()["walls"]
    walls[0]["length_mm"] += 1000
    before, after = boq(), boq(house(walls=walls))
    assert qty(after)["Bricks"] > qty(before)["Bricks"]
    for module in ("foundation", "plaster"):
        assert measure(after, module) > measure(before, module)


def test_columns():
    r = boq(ExtractionResult(columns=[{"label": "C1", "count": 4}]), ["column"], wastage_percent=0)
    assert r.breakdown["column_m3"] == 0.828
    assert r.breakdown["column_footing_m3"] == 1.2
    assert qty(r)["Steel"] == 220.2


def test_columns_take_the_place_of_brickwork():
    with_columns = house(columns=[{"label": "C1", "count": 4}])
    assert boq(with_columns, ["brickwork", "column"]).breakdown["brickwork_m3"] == pytest.approx(
        boq(with_columns, ["brickwork"]).breakdown["brickwork_m3"] - 0.828, abs=0.0011)


def test_opening_is_deducted_at_the_thickness_of_its_wall():
    def deducted(wall):
        r = boq(house(openings=[{"label": "D2", "count": 1, "wall": wall}]), ["brickwork"])
        return r.breakdown["openings_deducted_m3"]
    assert deducted("W2") == pytest.approx(0.75 * 2.1 * 0.115, abs=0.0006)
    assert deducted(None) == deducted("X7") == pytest.approx(0.75 * 2.1 * 0.23, abs=0.0006)


def test_wall_finish():
    assert "Whitewash" not in qty(boq())
    white = qty(boq(wall_finish="whitewash"))
    assert white["Whitewash"] == 136.78 and "Putty and paint" not in white
    assert not {"Whitewash", "Putty and paint"} & qty(boq(wall_finish="none")).keys()


def test_electrical_points():
    assert qty(boq(house(electrical_points=25)))["Switches and boxes"] == 25
    assert qty(boq(house(rooms=[])))["Switches and boxes"] == 12  # one inner wall, so two rooms


def test_works_add_up_to_the_total_except_for_rounding():
    r = boq()
    assert 0 <= r.total_cost - sum(w.amount for w in r.works) < 500


def test_without_modules_nothing_changes():
    r = compute_boq(house(), LABELS, RATES)
    assert [w.module for w in r.works] == ["brickwork", "slab", "doors_windows"]
    assert list(qty(r)) == ["Bricks", "Cement", "Sand", "Aggregate", "Steel", "Doors", "Windows"]


def test_modules_without_data_cost_nothing_and_never_fail():
    r = compute_boq(ExtractionResult(), {}, RATES, modules=list(ALL_MODULES))
    assert all(i.amount >= 0 for i in r.items)
    assert "Bricks" not in qty(r)
