"""The agent: read a sheet, check the reading, let Gemma re-look once, verify."""
import hashlib
import time

from app import config, gemma_client
from app.gemma_client import Control, Update, no_update
from app.schemas import ExtractionResult

MIN_WALL_MM, MAX_WALL_MM = 100, 100_000
PERIMETER_TOLERANCE = 0.12
LOW_CONFIDENCE = 0.5
MAX_LOW_CONFIDENCE_PROBLEMS = 5

_cache: dict[tuple[str, bool], tuple[ExtractionResult, list[str]]] = {}


def _is_internal(ex: ExtractionResult, tag: str) -> bool:
    label = ex.labels.get(tag)
    return label is not None and label.wall_kind == "internal"


def check_sheet(ex: ExtractionResult) -> list[str]:
    """Problems with a reading, in plain language. An empty list means it looks right."""
    if not ex.walls and "floor" not in ex.sheet_kind.lower():
        return []

    problems = []
    if not ex.walls:
        problems.append("This is a floor plan but no walls were read.")

    used = [item.label for item in (*ex.walls, *ex.openings, *ex.slabs, *ex.columns)]
    for tag in dict.fromkeys(used):
        if tag not in ex.labels:
            problems.append(f"Tag {tag} is used but you did not say what it is "
                            "(wall, door, window, slab or column).")

    for tag in dict.fromkeys(wall.label for wall in ex.walls):
        label = ex.labels.get(tag)
        if label and label.type == "wall" and not label.wall_kind:
            problems.append(f"Wall tag {tag} has no wall_kind: say if it is external or internal.")

    for tag in dict.fromkeys(opening.label for opening in ex.openings):
        label = ex.labels.get(tag)
        if label and label.type in ("wall", "slab", "column"):
            problems.append(f"{tag} is a {label.type}, but you counted it in openings. "
                            "Openings are only doors and windows.")

    for opening in ex.openings:
        wall = ex.labels.get(opening.wall or "")
        if opening.wall and (wall is None or wall.type != "wall"):
            problems.append(f"{opening.label} is said to sit in {opening.wall}, which is not a wall tag.")

    for wall in ex.walls:
        if not MIN_WALL_MM <= wall.length_mm <= MAX_WALL_MM:
            problems.append(f'Wall {wall.label} with the text "{wall.source_text}" was read as '
                            f"{wall.length_mm:g} mm, which is not a believable wall length.")

    # Outer walls should go once around the slab: catches missed and double-counted walls.
    if ex.walls and len(ex.slabs) == 1 and ex.slabs[0].length_mm and ex.slabs[0].width_mm:
        slab = ex.slabs[0]
        perimeter = 2 * (slab.length_mm + slab.width_mm)
        outer = sum(w.length_mm for w in ex.walls if not _is_internal(ex, w.label))
        if abs(outer - perimeter) > PERIMETER_TOLERANCE * perimeter:
            problems.append(f"The outer walls add up to {outer / 1000:.2f} m, but the slab "
                            f"{slab.label} has a perimeter of {perimeter / 1000:.2f} m. "
                            "A wall may be missing or counted twice.")

    unsure = [item for item in (*ex.walls, *ex.openings, *ex.slabs, *ex.columns) if item.confidence < LOW_CONFIDENCE]
    for item in unsure[:MAX_LOW_CONFIDENCE_PROBLEMS]:
        text = getattr(item, "source_text", "")
        quoted = f' (text "{text}")' if text else ""
        problems.append(f"You were not sure about {item.label}{quoted}: confidence {item.confidence:g}.")
    return problems


def _describe(ex: ExtractionResult, seconds: float) -> str:
    return (f"Read: Gemma read a {ex.sheet_kind.replace('_', ' ')} with {len(ex.walls)} wall segments, "
            f"{sum(o.count for o in ex.openings)} doors and windows, {len(ex.slabs)} slab(s) and "
            f"{len(ex.labels)} tags ({seconds:.0f} s).")


def _relook(image: bytes, first: ExtractionResult, problems: list[str],
            steps: list[str], on_update: Update, control: Control | None) -> tuple[ExtractionResult, list[str], list[str]]:
    """Ask Gemma once more. Returns the reading to use, its problems, and Gemma's notes."""
    if control:
        control.left_s = min(control.left_s, config.RELOOK_LIMIT_S)
    try:
        answer = gemma_client.review(image, first, problems, on_update=on_update, control=control)
    except gemma_client.Removed:
        raise
    except gemma_client.TookTooLong:
        steps.append("Re-look: stopped, because Gemma took too long; the first reading is used.")
        return first, problems, []
    except Exception as e:  # a failed re-look must never lose the first reading
        steps.append(f"Re-look skipped ({e}); the first reading is used.")
        return first, problems, []

    notes = " ".join(answer.notes)
    if answer.decision != "fixed":
        steps.append(f"Re-look: Gemma kept its reading. {notes}".strip())
        return first, problems, answer.notes

    left = check_sheet(answer.reading)
    if len(left) > len(problems):
        steps.append(f"Re-look: Gemma's new reading had more problems ({len(left)} instead of "
                     f"{len(problems)}); the first reading is used.")
        return first, problems, answer.notes

    steps.append(f"Re-look: Gemma corrected its reading. {notes}".strip())
    steps.append(f"Verify: {len(left)} problem(s) left." if left else "Verify: no problems left.")
    summary = answer.reading.summary or first.summary
    return answer.reading.model_copy(update={"summary": summary}), left, answer.notes


def read_sheet(image: bytes, review: bool = True,
               on_update: Update = no_update, control: Control | None = None) -> tuple[ExtractionResult, list[str]]:
    """Read one sheet. Returns the reading and a log of the agent's steps."""
    key = (hashlib.sha256(image).hexdigest(), review)
    if key in _cache:
        return _cache[key]

    start = time.perf_counter()
    reading = gemma_client.extract(image, on_update=on_update, control=control)
    steps = [_describe(reading, time.perf_counter() - start)]

    on_update("checking", "")
    problems = check_sheet(reading)
    notes: list[str] = []
    if not problems:
        steps.append("Check: no problems found.")
    else:
        steps.append(f"Check: {len(problems)} problem(s): {' | '.join(problems)}")
        if review:
            on_update("relook", problems[0])
            reading, problems, notes = _relook(image, reading, problems, steps, on_update, control)
        else:
            steps.append("Re-look: turned off; the problems are listed as warnings.")

    warnings = [*reading.warnings, *(f"Gemma: {n}" for n in notes), *(f"Check: {p}" for p in problems)]
    result = reading.model_copy(update={"warnings": warnings}), steps
    _cache[key] = result
    return result
