"""
Prompt templates sent to Gemma.

Gemma's job is ONLY to read the drawing and return structured JSON:
which tags exist and what they are, the dimension text, and the counts.
It must never calculate quantities or costs: Python does that (calc.py),
and Python fills in standard sizes for anything not written (labels.py).
Its second job is to choose which kinds of work a drawing needs; Python checks that choice (work.py).
"""
import json

# The JSON shape we want back from the extraction prompt.
# Shown to Gemma as an example so it copies the structure exactly.
EXTRACTION_SCHEMA_EXAMPLE = {
    "sheet_kind": "floor_plan",
    "floor_level": "ground",
    "summary": "Ground floor plan of a 2-bedroom house, about 9 m x 6 m. Outer walls are tagged W1 "
               "and inner walls W2; there are 2 door tags and 1 window tag. The dimension near the "
               "kitchen is hard to read.",
    "scale_note": "All dimensions in mm",
    "labels": {
        "W1": {"type": "wall", "wall_kind": "external", "material": None,
               "thickness_mm": 230, "height_mm": None, "width_mm": None},
        "W2": {"type": "wall", "wall_kind": "internal", "material": None,
               "thickness_mm": None, "height_mm": None, "width_mm": None},
        "D1": {"type": "door", "wall_kind": None, "material": None,
               "thickness_mm": None, "height_mm": 2100, "width_mm": 900},
        "WN1": {"type": "window", "wall_kind": None, "material": None,
                "thickness_mm": None, "height_mm": None, "width_mm": None},
        "S1": {"type": "slab", "wall_kind": None, "material": None,
               "thickness_mm": None, "height_mm": None, "width_mm": None},
    },
    "walls": [
        {"label": "W1", "length_mm": 4500, "source_text": "4500", "confidence": 0.9}
    ],
    "openings": [
        {"label": "D1", "count": 3, "wall": "W2", "confidence": 0.95}
    ],
    "slabs": [
        {"label": "S1", "length_mm": 8500, "width_mm": 5000, "area_m2": None, "confidence": 0.8}
    ],
    "columns": [{"label": "C1", "count": 4, "confidence": 0.9}],
    "rooms": [{"name": "Bedroom", "confidence": 0.9}],
    "electrical_points": None,
    "warnings": ["Dimension near kitchen wall unreadable"],
}


def extraction_prompt() -> str:
    """Prompt 1: read ONE drawing -> labels, walls, openings, slabs."""
    return f"""You are a quantity surveyor reading an architectural floor plan.
The image may be a CAD print, a phone photo of a printed drawing, or a hand drawing.

STEP 0 - SHEET. Set "sheet_kind" to what this sheet is: "floor_plan", "schedule",
"elevation", "section", "site_plan" or "other".
Set "floor_level" to "upper" ONLY if the title or notes say it is a first, second, upper or typical
floor or a terrace. Set it to "ground" if they say ground floor. Otherwise "unknown".

STEP 1 - LABELS. Find every tag written on the drawing that names a building element
(for example W1, W2, D1, D2, WN1, V1, S1). For each tag, put an entry in "labels":
  - "type": "wall", "door", "window" or "slab". Use the legend, schedule or notes if
    the drawing has them. Otherwise decide from where the tag sits: next to a wall
    line = wall; at an opening with a door swing arc = door; at an opening drawn with
    thin parallel lines = window; inside the plan naming a roof/floor slab = slab.
    "type" may also be "column": a small filled or hatched square, rectangle or circle,
    usually tagged C1, C2.
  - "wall_kind" (walls only): "external" for the outer boundary walls, "internal"
    for walls inside the building. Every wall tag needs one of the two; never null.
  - Sizes ("thickness_mm", "height_mm", "width_mm", "material"): fill them ONLY if they
    are WRITTEN on the drawing, e.g. a door/window schedule ("D1 900x2100"), a legend,
    or a note ("all external walls 230 thk", "floor height 3.0 m"). Otherwise null.
    Never guess sizes; missing sizes are filled in later with standard values.
  - If the drawing has NO tags at all, make your own: "EXT" for outer walls, "INT"
    for inner walls, "D" for doors, "WN" for windows, "S" for the slab, and add a
    warning: "Drawing has no tags; tags were assigned automatically".

STEP 2 - WALLS. For every wall segment, report its tag and its length in mm using the
DIMENSION TEXT WRITTEN ON THE DRAWING for that segment.
  - Put the exact text you read into "source_text" (for example "4500" or "4.5 m").
  - Convert to millimetres for "length_mm" (4.5 m -> 4500; 15'-0" -> 4572).
  - NEVER estimate a length from how long the line looks.
  - Report each physical wall segment exactly once.
  - Each segment is its own entry, even when another has the same tag and the same length.
    A rectangular building has at least 4 outer entries: top, right, bottom and left. Two
    outer walls of 9000 and two of 6000 are FOUR entries, not two.
  - Go around the outside of the building first, wall by wall. Then list every wall inside
    the building that divides rooms, using the dimension drawn beside it.
  - If no dimension text is readable for a segment, leave it out and add a warning
    saying which wall it was.

STEP 3 - DOORS and WINDOWS. Count how many times each door/window tag appears.
Only door and window tags go in "openings", never wall tags.
Report one entry per tag with its total "count".
Give each entry the tag of the wall it sits in as "wall". If the same door or window tag sits in
walls with different tags, make one entry for each wall tag, each with its own count.

STEP 4 - SLABS. For each slab tag, report the overall length and width in mm from the
dimensions on the drawing. Only fill "area_m2" if an area is written and the
length/width are not; otherwise null. If no slab is tagged, report one slab "S" using
the overall outside dimensions of the building, and add the warning
"No slab tag; slab assumed over the whole plan".

STEP 4B - COLUMNS, ROOMS, ELECTRICAL. Report only what is drawn.
  - "columns": one entry per column tag with its total count. Most small plans have NONE: then
    use []. A wall corner, a wall end or a thick wall is NOT a column.
  - "rooms": one entry for every enclosed room. Use the name written in it, or "" if there is none.
    Rooms without a name count too: a plan that inner walls divide into 3 spaces has 3 entries.
  - "electrical_points": the number of light, fan, switch and socket symbols if they are drawn.
    Otherwise null. Never guess.

STEP 5 - SUMMARY. In "summary", write 2-4 plain sentences for the user: what the sheet
shows (title, floor or building if written; rough overall size), the main things you read
(wall tags, doors, windows, slabs) and anything you could not read clearly. Only describe
what is on the sheet; no quantities or costs.

RULES
  - This image may be one sheet of a larger set. If it is NOT a floor plan (an
    elevation, section, site plan, detail or a schedule/legend sheet), fill only
    "labels" with any sizes written on it, leave "walls", "openings" and "slabs" empty,
    and add the warning "Not a floor plan; used for sizes only".
  - "confidence" is a number from 0 to 1: how sure you are about that entry.
    Use a low value for blurry, rotated, overlapping or hand-written text you are unsure of.
  - Do NOT calculate areas, volumes, materials or costs. Only report what you read.

Reply with ONLY a JSON object in exactly this shape (no markdown, no explanation):
{json.dumps(EXTRACTION_SCHEMA_EXAMPLE, indent=2)}
"""


def review_prompt(previous_json: str, problems: list[str]) -> str:
    """Prompt 2 (agent re-look): Gemma sees the drawing again with the checker's problems."""
    numbered = "\n".join(f"  {i}. {p}" for i, p in enumerate(problems, 1))
    return f"""You read this drawing before. A checker found these problems with your reading:
{numbered}

Look at the drawing again, carefully, for each problem:
  - If your reading was wrong (a wall missed or counted twice, a misread number, a tag
    with no type), fix it.
  - If your reading was right (for example the building is not a rectangle, or the text
    really is unreadable), keep it and say why.
Same rules as before: lengths only from dimension text written on the drawing, never
measured from the image; do not calculate quantities or costs.

Reply with ONLY a JSON object (no markdown):
{{"decision": "fixed" or "kept",
  "notes": ["one short sentence per problem: what you found and what you did"],
  "reading": <your COMPLETE reading, in exactly the same shape as before, including "summary">}}

YOUR EARLIER READING:
{previous_json}
"""


MODULES = {
    "brickwork": "brick walls above the floor",
    "slab": "concrete roof or floor slab",
    "doors_windows": "supply of the doors and windows",
    "column": "concrete columns and their footings; only if columns were read",
    "foundation": "footing and brickwork below the ground floor walls",
    "plinth_beam": "concrete beam on top of the foundation",
    "ground_floor": "filling and concrete under the ground floor",
    "lintel": "concrete beam above every door and window",
    "roof_beam": "concrete beams on the walls, carrying the slab",
    "plaster": "plaster on walls and ceiling",
    "floor_tiles": "floor tiles and skirting",
    "wall_finish": "paint or whitewash",
    "wiring": "electric wires, conduit, switches and distribution board; no lamps or fans",
}


def work_prompt(reading_json: str) -> str:
    """Prompt 3: which work does this drawing need? Text only, no picture."""
    modules = "\n".join(f'  - "{name}": {what}' for name, what in MODULES.items())
    return f"""You are a quantity surveyor planning the material estimate for ONE drawing.
Below is what was read from it. Decide for EVERY module in this list whether the estimate needs it:
{modules}

Think about what this drawing really is:
  - A building that stands on the ground needs foundation, plinth_beam and ground_floor, even
    though a floor plan does not show them.
  - A first, upper or typical floor stands on the floor below: no foundation, plinth_beam or
    ground_floor.
  - A boundary wall, or walls without a roof, needs no slab, roof_beam, floor_tiles or wiring.
  - A shed, garage, parking or store may not need floor_tiles.
  - Never choose column unless columns were read.
  - An ordinary enclosed building with rooms needs all the finishes and the wiring.
Leave a module out only for a reason that you can see in the reading. If nothing speaks against
a module, use it.

In "reason", write one short sentence about THIS drawing that names what you saw (rooms, tags,
title). No quantities, sizes or costs that are not in the reading, and no calculations.

Reply with ONLY a JSON object (no markdown), with every module exactly once:
{{"modules": [{{"name": "brickwork", "use": true, "reason": "Walls W1 and W2 were read."}}]}}

THE READING:
{reading_json}
"""
