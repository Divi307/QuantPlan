from app.progress import Tracker
from app.schemas import SheetProgress


def track(*updates):
    sheet = SheetProgress(name="plan.png")
    tracker = Tracker(sheet)
    percents = []
    for step, text in updates:
        tracker(step, text)
        percents.append(sheet.percent)
    return sheet, percents


def test_partial_reply_becomes_live_counts():
    text = ('{"sheet_kind": "floor_plan", "summary": "x", "labels": {"W1": {"type": "wall"}, "D1": {"type": "door"}},'
            ' "walls": [{"label": "W1", "length_mm": 9000}, {"label": "W2", "length_mm": 6000}],'
            ' "openings": [{"label": "D1", "count": 2}, {"label": "WN1", "cou')
    sheet, _ = track(("writing", text))
    assert sheet.found.model_dump() == {"tags": 2, "walls": 2, "openings": 2, "slabs": 0}
    assert sheet.activity == "Counting doors and windows: D1 × 2"


def test_half_written_number_is_not_shown():
    sheet, _ = track(("writing", '{"labels": {}, "walls": [{"label": "W1", "length_mm": 90'))
    assert sheet.found.walls == 0
    assert sheet.activity == "Reading walls"


def test_words_in_the_summary_are_not_mistaken_for_sections():
    sheet, _ = track(("writing", '{"sheet_kind": "floor_plan", "summary": "Shows walls and slabs'))
    assert sheet.activity == "Describing the sheet"


def test_thinking_shows_the_last_whole_sentence():
    sheet, _ = track(("thinking", "**Finding tags**\n\nThe top wall is W1. It is 9000 long. Now the le"))
    assert sheet.activity == "Thinking: It is 9000 long."


def test_busy_server_is_explained():
    sheet, _ = track(("busy", "15"))
    assert sheet.activity == "Gemma's servers are busy. Trying again in 15 s"


def test_percent_never_goes_back():
    _, percents = track(
        ("sending", ""), ("thinking", "a" * 500), ("thinking", "a" * 5000),
        ("writing", '{"labels": {'), ("writing", '{"labels": {}, "walls": ['),
        ("busy", "5"), ("sending", ""), ("writing", '{"labels": {'), ("checking", ""), ("relook", "A wall may be missing."),
        ("thinking", "Hm."), ("writing", '{"reading": {"labels": {}, "walls": ['))
    assert percents == sorted(percents)
    assert percents[1] < percents[2]  # longer thinking moves the bar
    assert percents[-1] < 100


def test_rate_limit_is_explained():
    sheet, _ = track(("limit", "22"))
    assert sheet.activity == "Gemma's rate limit is reached. Trying again in 22 s"


def test_choosing_the_work_is_shown():
    sheet, _ = track(("planning", ""), ("sending", ""), ("writing", '{"modules": [{"name": "slab", "reason": "\\"walls\\": 5'))
    assert (sheet.activity, sheet.percent) == ("Choosing the work", 97)


def test_rooms_and_columns_are_sections():
    sheet, _ = track(("writing", '{"slabs": [{"label": "S1"}], "columns": [{"label": "C1"}], "rooms": [{"name": "Hall"}'))
    assert sheet.activity == "Reading rooms"
    assert sheet.found.slabs == 1
