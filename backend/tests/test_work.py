import pytest

from app.modules import ALL_MODULES
from app.schemas import ExtractionResult, WorkPlan
from app.work import describe, verify

HOUSE = ExtractionResult(
    walls=[{"label": "W1", "length_mm": 5000}], openings=[{"label": "D1", "count": 1}],
    slabs=[{"label": "S1", "length_mm": 5000, "width_mm": 4000}])
BELOW = {"foundation", "plinth_beam", "ground_floor"}


def plan(on=ALL_MODULES, **reasons):
    return WorkPlan(modules=[{"name": m, "use": m in on, "reason": reasons.get(m, "Seen.")} for m in ALL_MODULES])


def used(reading, chosen):
    return {c.name for c in verify(reading, chosen) if c.use}


def choice(reading, chosen, name):
    return next(c for c in verify(reading, chosen) if c.name == name)


def without(*fields, **over):
    return ExtractionResult.model_validate(HOUSE.model_dump() | {f: [] for f in fields} | over)


def test_always_all_modules_in_order():
    for chosen in (None, WorkPlan(), plan()):
        assert tuple(c.name for c in verify(HOUSE, chosen)) == ALL_MODULES


def test_gemmas_choice_and_reason_are_kept():
    c = choice(HOUSE, plan(set(ALL_MODULES) - {"floor_tiles"}, floor_tiles="It is a shed."), "floor_tiles")
    assert (c.use, c.reason, c.chosen_by) == (False, "It is a shed.", "gemma")


def test_invented_and_missing_modules():
    chosen = WorkPlan(modules=[{"name": "swimming_pool", "use": True}, {"name": "plaster", "use": False}])
    assert choice(HOUSE, chosen, "plaster").chosen_by == "gemma"
    wiring = choice(HOUSE, chosen, "wiring")
    assert (wiring.use, wiring.chosen_by) == (True, "rule")


@pytest.mark.parametrize("missing, off", [
    ("walls", {"brickwork", "foundation", "plinth_beam", "plaster", "wall_finish", "ground_floor", "roof_beam",
               "floor_tiles", "wiring"}),
    ("slabs", {"slab", "ground_floor", "roof_beam", "floor_tiles"}),
    ("openings", {"lintel", "doors_windows"}),
])
def test_no_data_no_module(missing, off):
    for chosen in (None, plan()):
        assert used(without(missing), chosen) == set(ALL_MODULES) - off - {"column"}


def test_invented_column_is_dropped():
    c = choice(HOUSE, plan(), "column")
    assert (c.use, c.chosen_by) == (False, "rule")
    assert "no columns were read" in c.reason
    assert "column" in used(without(columns=[{"label": "C1", "count": 4}]), plan(()))
    assert not choice(without(columns=[{"label": "C1", "count": 0}]), plan(), "column").use


def test_what_was_read_is_always_included():
    chosen = verify(HOUSE, plan(()))
    assert {c.name for c in chosen if c.use} == {"brickwork", "slab", "doors_windows", "lintel"}
    assert all(c.chosen_by == "rule" and "Gemma" in c.reason for c in chosen if c.use)


def test_upper_floor_has_no_foundation():
    upper = without(floor_level="upper")
    assert not BELOW & used(upper, plan())
    assert not BELOW & used(upper, None)
    assert choice(upper, plan(), "foundation").chosen_by == "rule"


def test_ground_floor_has_one_and_unknown_is_up_to_gemma():
    assert BELOW <= used(without(floor_level="ground"), plan(()))
    assert not BELOW & used(HOUSE, plan(()))
    assert BELOW <= used(HOUSE, plan())
    assert BELOW <= used(HOUSE, None)


def test_step_says_who_chose():
    line = describe(verify(HOUSE, plan(set(ALL_MODULES) - {"column"}, column="No columns were read.")), True)
    assert line == "Plan: Gemma chose 12 of 13 modules. Left out: column (No columns were read)."
    line = describe(verify(HOUSE, None), False)
    assert line.startswith("Plan: Gemma had no time, so the standard rules chose 12 modules.")
    line = describe(verify(HOUSE, plan(set(ALL_MODULES) - {"lintel"})), True)
    assert line.startswith("Plan: Gemma chose 11 of 13 modules. Added by the rules: lintel")
