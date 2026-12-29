"""
Prompt templates sent to Gemma.

Gemma's job is ONLY to read the drawing and return structured JSON:
which tags exist and what they are, the dimension text, and the counts.
It must never calculate quantities or costs: Python does that (calc.py),
and Python fills in standard sizes for anything not written (labels.py).
"""
import json

# The JSON shape we want back from the extraction prompt.
# Shown to Gemma as an example so it copies the structure exactly.
EXTRACTION_SCHEMA_EXAMPLE = {
    "sheet_kind": "floor_plan",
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
        {"label": "D1", "count": 3, "confidence": 0.95}
    ],
    "slabs": [
        {"label": "S1", "length_mm": 8500, "width_mm": 5000, "area_m2": None, "confidence": 0.8}
    ],
    "warnings": ["Dimension near kitchen wall unreadable"],
}


def extraction_prompt() -> str:
    """Prompt 1: read ONE drawing -> labels, walls, openings, slabs."""
    return f"""You are a quantity surveyor reading an architectural floor plan.
The image may be a CAD print, a phone photo of a printed drawing, or a hand drawing.

STEP 0 - SHEET. Set "sheet_kind" to what this sheet is: "floor_plan", "schedule",
"elevation", "section", "site_plan" or "other".

STEP 1 - LABELS. Find every tag written on the drawing that names a building element
(for example W1, W2, D1, D2, WN1, V1, S1). For each tag, put an entry in "labels":
  - "type": "wall", "door", "window" or "slab". Use the legend, schedule or notes if
    the drawing has them. Otherwise decide from where the tag sits: next to a wall
    line = wall; at an opening with a door swing arc = door; at an opening drawn with
    thin parallel lines = window; inside the plan naming a roof/floor slab = slab.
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

STEP 4 - SLABS. For each slab tag, report the overall length and width in mm from the
dimensions on the drawing. Only fill "area_m2" if an area is written and the
length/width are not; otherwise null. If no slab is tagged, report one slab "S" using
the overall outside dimensions of the building, and add the warning
"No slab tag; slab assumed over the whole plan".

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
