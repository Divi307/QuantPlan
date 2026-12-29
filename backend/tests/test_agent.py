import pytest

from app import agent, gemma_client
from app.schemas import ExtractionResult, ReviewResult

GOOD = ExtractionResult(
    labels={
        "W1": {"type": "wall", "wall_kind": "external"},
        "W2": {"type": "wall", "wall_kind": "internal"},
        "S1": {"type": "slab"},
    },
    walls=[{"label": "W1", "length_mm": n, "source_text": str(n)} for n in (9000, 6000, 9000, 6000)]
    + [{"label": "W2", "length_mm": 6000, "source_text": "6000"}],
    slabs=[{"label": "S1", "length_mm": 9000, "width_mm": 6000}],
    summary="A house.",
)
MISSED = GOOD.model_copy(update={"walls": GOOD.walls[1:]})


@pytest.fixture(autouse=True)
def clear_cache():
    agent._cache.clear()


@pytest.fixture
def gemma(monkeypatch):
    """Fake Gemma: set .reading and .answer; .reviews records the re-look calls."""
    class Fake:
        reading = GOOD
        answer = None  # a ReviewResult, or an exception to raise
        reviews: list = []

    fake = Fake()
    fake.reviews = []

    def review(image, previous, problems, on_update=None, control=None):
        fake.reviews.append(problems)
        if isinstance(fake.answer, Exception):
            raise fake.answer
        return fake.answer

    monkeypatch.setattr(gemma_client, "extract", lambda image, use_cache=True, on_update=None, control=None: fake.reading)
    monkeypatch.setattr(gemma_client, "review", review)
    return fake


def test_checker_passes_a_consistent_plan():
    assert agent.check_sheet(GOOD) == []


def test_checker_finds_missing_wall_untyped_tag_and_bad_length():
    bad = ExtractionResult.model_validate(MISSED.model_dump() | {
        "walls": [w.model_dump() for w in MISSED.walls]
        + [{"label": "W2", "length_mm": 4.5, "source_text": "4.5"}],
        "openings": [{"label": "D9", "count": 1}],
    })
    text = "\n".join(agent.check_sheet(bad))
    assert "perimeter of 30.00 m" in text
    assert "Tag D9" in text
    assert "4.5 mm" in text


def test_schedule_sheet_is_not_checked():
    schedule = ExtractionResult(sheet_kind="schedule", labels={"D1": {"type": "door"}})
    assert agent.check_sheet(schedule) == []


def test_good_reading_needs_no_second_call(gemma):
    reading, steps = agent.read_sheet(b"img")
    assert gemma.reviews == []
    assert steps[-1] == "Check: no problems found."
    assert len(reading.walls) == 5


def test_agent_accepts_gemmas_fix(gemma):
    gemma.reading = MISSED
    gemma.answer = ReviewResult(decision="fixed", notes=["Added the north wall."], reading=GOOD)
    reading, steps = agent.read_sheet(b"img")
    assert len(gemma.reviews) == 1
    assert len(reading.walls) == 5
    assert "Gemma: Added the north wall." in reading.warnings
    assert steps[-1] == "Verify: no problems left."
    assert GOOD.warnings == MISSED.warnings == []  # cached readings never change


def test_agent_rejects_a_fix_that_is_worse(gemma):
    gemma.reading = MISSED
    worse = ExtractionResult.model_validate(
        MISSED.model_dump() | {"openings": [{"label": "D9", "count": 1}]})
    gemma.answer = ReviewResult(decision="fixed", notes=["Added a door."], reading=worse)
    reading, steps = agent.read_sheet(b"img")
    assert reading.openings == []
    assert "more problems" in steps[-1]
    assert any(w.startswith("Check:") for w in reading.warnings)


def test_failed_relook_keeps_first_reading(gemma):
    gemma.reading = MISSED
    gemma.answer = RuntimeError("503 UNAVAILABLE")
    reading, steps = agent.read_sheet(b"img")
    assert len(reading.walls) == 4
    assert "503" in steps[-1]


def test_checker_finds_wall_without_side():
    data = GOOD.model_dump()
    data["labels"]["W2"]["wall_kind"] = None
    problems = agent.check_sheet(ExtractionResult.model_validate(data))
    assert any("W2" in p and "external or internal" in p for p in problems)


def test_checker_finds_wall_counted_as_opening():
    data = GOOD.model_dump() | {"openings": [{"label": "W1", "count": 5}]}
    problems = agent.check_sheet(ExtractionResult.model_validate(data))
    assert any("W1 is a wall" in p and "openings" in p for p in problems)


def test_checker_finds_opening_in_something_that_is_no_wall():
    data = GOOD.model_dump()
    data["labels"]["D1"] = {"type": "door"}
    data["openings"] = [{"label": "D1", "count": 1, "wall": "W1"}, {"label": "D1", "count": 1, "wall": None}]
    assert agent.check_sheet(ExtractionResult.model_validate(data)) == []
    data["openings"][0]["wall"] = "S1"
    problems = agent.check_sheet(ExtractionResult.model_validate(data))
    assert len(problems) == 1 and "D1" in problems[0] and "S1" in problems[0]


def test_odd_words_do_not_cost_the_reading():
    odd = ExtractionResult.model_validate({"floor_level": "first", "rooms": [{"name": None}]})
    assert (odd.floor_level, odd.rooms[0].name) == ("unknown", "")
