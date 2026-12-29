from app.labels import merge_sheets, resolve_labels
from app.schemas import ExtractionResult


def test_sizes_written_on_drawing_win_over_standard():
    ex = ExtractionResult(labels={"D1": {"type": "door", "width_mm": 1000, "height_mm": 2400}})
    d1 = resolve_labels(ex)["D1"]
    assert (d1.width_mm, d1.height_mm) == (1000, 2400)
    assert d1.assumed == []


def test_missing_sizes_use_standard_and_are_marked():
    labels = resolve_labels(ExtractionResult(labels={
        "W1": {"type": "wall", "wall_kind": "external"},
        "W2": {"type": "wall", "wall_kind": "internal", "thickness_mm": 150},
    }))
    assert labels["W1"].thickness_mm == 230
    assert labels["W1"].assumed == ["material", "thickness_mm", "height_mm"]
    assert labels["W2"].thickness_mm == 150
    assert labels["W2"].height_mm == 3000
    assert "thickness_mm" not in labels["W2"].assumed


def test_wall_without_kind_defaults_to_external():
    w9 = resolve_labels(ExtractionResult(labels={"W9": {"type": "wall"}}))["W9"]
    assert w9.wall_kind == "external"
    assert w9.thickness_mm == 230
    assert "wall_kind" in w9.assumed


def test_tags_gemma_forgot_to_describe_are_guessed():
    labels = resolve_labels(ExtractionResult(
        walls=[{"label": "EXT", "length_mm": 5000}],
        openings=[{"label": "D", "count": 1}, {"label": "WN", "count": 1}],
        slabs=[{"label": "S", "area_m2": 20}],
    ))
    assert {k: v.type for k, v in labels.items()} == {
        "EXT": "wall", "D": "door", "WN": "window", "S": "slab"}
    assert all("type" in v.assumed for v in labels.values())


def test_schedule_sheet_fills_sizes_for_plan_sheet():
    plan = ExtractionResult(
        labels={"D1": {"type": "door"}},
        openings=[{"label": "D1", "count": 2}],
        warnings=["blurry corner"],
    )
    schedule = ExtractionResult(
        sheet_kind="schedule",
        labels={"D1": {"type": "door", "width_mm": 750, "height_mm": 2100}},
    )
    merged = merge_sheets([("plan.jpg", plan), ("schedule.jpg", schedule)])
    d1 = resolve_labels(merged)["D1"]
    assert d1.width_mm == 750
    assert d1.assumed == []
    assert merged.openings[0].sheet == "plan.jpg"
    assert merged.warnings == ["plan.jpg: blurry corner"]
    # the cached readings must not change
    assert plan.openings[0].sheet is None
    assert plan.labels["D1"].width_mm is None


def test_columns_and_rooms_are_merged():
    a = ExtractionResult(columns=[{"label": "C1", "count": 4}], rooms=[{"name": "Hall"}])
    merged = merge_sheets([("a.png", a), ("b.png", a)])
    assert [(c.label, c.sheet) for c in merged.columns] == [("C1", "a.png"), ("C1", "b.png")]
    assert len(merged.rooms) == 2
    c1 = resolve_labels(merged)["C1"]
    assert (c1.type, c1.width_mm, c1.thickness_mm, c1.height_mm) == ("column", 230, 300, 3000)


def test_other_files_may_use_a_tag_for_something_else():
    a = ExtractionResult(labels={"S1": {"type": "slab"}})
    b = ExtractionResult(labels={"S1": {"type": "window"}})
    assert len(merge_sheets([("a p1", a), ("a p2", b)]).warnings) == 1
    assert merge_sheets([("a.png", a), ("b.png", b)], ["a.png", "b.png"]).warnings == []
