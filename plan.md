# Drawing Quantity & Cost Tool: Build Plan

> **Changed by [update.md](update.md):** work modules chosen by Gemma, one bill per drawing, tags per file (Tasks 15–21).

> **For the agent building this:** Tasks 1–8 (the backend) are done. On 2026-12-29 the Streamlit frontend was
> replaced by Angular and the deployment target became Docker on Azure: Tasks 9–12 are that change. The
> Streamlit version is in git history (`348dea1`). Use `executing-plans`.

**Goal:** a web app where the user uploads a building's drawings (images and/or PDFs) or photographs one,
Gemma 4 reads them, and Python turns the reading into a Bill of Quantities (BOQ) with a cost in rupees.

**Architecture:** a FastAPI backend sends each sheet to Gemma in its own call, checks the reading, lets Gemma
re-look once if something is wrong, then merges all sheets into one project. Pure Python functions calculate
quantities and cost. Reading runs as a background job that the page polls. An Angular app is compiled to static
files, which the same FastAPI process serves, so there is one Docker image and one port.

**Tech stack:** Python 3.13, FastAPI, Pydantic v2, `google-genai`, Pillow, pypdfium2, pytest; Angular 22, Angular
Material, SCSS, Vitest; Docker. Node is only used to build.

**Context:** hackathon entry (HACKCEMBER 26, "Best Use of Gemma 4"), one developer. This file is the full
spec; no other document is needed.

---

## 1. What the user sees

1. **Drawings.** Drop images or PDFs, or take a photo on a phone, then press **Read drawings**. Each sheet shows
   its progress. Then the drawing appears beside what Gemma read from it, and every reading can be corrected.
2. **Rates.** One table of prices, prefilled. Press **Calculate cost**.
3. **Cost.** Total, Bill of Quantities, fixed building norms and the breakdown. Any later edit updates the cost at
   once, with no new Gemma call.

The user never sets up tags and never edits norms.

## 2. Global constraints (apply to every task)

- **Gemma only**, through the Gemini API (`google-genai`). Default model `gemma-4-26b-a4b-it`, alternative
  `gemma-4-31b-it` (slower). No `gemini-*` model or other company's model anywhere; breaking this disqualifies the entry.
- The model name is set in one place, `GEMMA_MODEL` in `backend/app/config.py`. The app refuses to start if it
  doesn't begin with `gemma-`.
- **Gemma reads, Python calculates.** Gemma never returns an area, volume, quantity or cost it worked out itself.
- Lengths come from dimension text written on the drawing, never from measuring pixels.
- `GEMINI_API_KEY` lives only in `backend/.env` (gitignored) or, when deployed, an Azure secret. Never commit it, print it or
  send it to the browser.
- Norms are fixed. A request that contains norms is rejected with 422.
- Limits: 15 MB per file, 30 sheets per request, 3 Gemma calls at a time, image long side at most 2000 px.
- No database. Caches, jobs and previews are in memory and disappear on restart, so run exactly one container
  replica with one worker.
- No request may run for minutes: Azure's web front end cuts requests off after about 4 minutes.
- Automated tests never call the real API.

## 3. Rules for the single run

- Don't stop to ask questions: every decision is in this file. For anything small it leaves open, take the
  simplest option and list it in the final report.
- Write each task's tests first, see them fail, then implement. Don't start a task while the previous one fails.
- Never change an expected number in a test to make it pass. The numbers are worked out by hand; fix the code.
- **If there is no `GEMINI_API_KEY`:** finish all tasks anyway (nothing in them needs it) and report that
  live reading is untested.
- Section 5 needs a person (key, real photos, deployment). Don't attempt or fake it; list it as remaining.

### Files to create

```
.gitignore   .dockerignore   README.md   Dockerfile
backend/
  requirements.txt   requirements-dev.txt   pytest.ini   .env.example
  app/
    config.py        model name, key, paths, limits
    schemas.py       all JSON shapes
    calc.py          quantities + cost (pure)
    labels.py        merge sheets, fill standard sizes (pure)
    prompts.py       the two Gemma prompts
    gemma_client.py  every Gemma call: image prep, retries, JSON parsing, cache, logs
    agent.py         read -> check -> re-look -> verify
    sheets.py        uploads -> sheets: PDF splitting, limits, previews
    jobs.py          background reading jobs, 3 Gemma calls at a time
    progress.py      streamed reply -> live progress per sheet (pure)
    main.py          HTTP routes, serves the built frontend
    defaults/        rates.json  norms.json  standard_sizes.json
  tests/             test_calc.py  test_labels.py  test_agent.py  test_api.py
  scripts/           make_samples.py  feasibility_test.py
  samples/           generated drawings + *.truth.json
frontend/            Angular app
  proxy.conf.json    sends API calls to port 8000 during development
  src/styles.scss    palette, font, Material theme
  src/app/
    models.ts  api.ts  store.ts  rupees.ts
    upload/  readings/  rates/  cost/      one component each
```

`app/` has no `__init__.py`; `pytest.ini` sets the path.

---

## 4. Tasks

### Task 1: Project setup

**Produces:** `config.GEMMA_MODEL`, `GEMINI_API_KEY`, `ENABLE_THINKING`, `MAX_IMAGE_SIDE_PX`, `BACKEND_DIR`,
`LOG_DIR`, `DEFAULTS_DIR`, `CORS_ORIGINS`.

- [x] `git init` if needed. `.gitignore`: `__pycache__/`, `.pytest_cache/`, `backend/.venv/`, `backend/.env`,
  `backend/logs/`, `node_modules/`, `frontend/dist/`, `frontend/.angular/`.
- [x] `backend/requirements.txt`:

```
fastapi==0.165.1
uvicorn[standard]==0.55.0
pydantic==2.14.4
google-genai==3.7.0
pillow==13.0.0
python-multipart==0.0.34
python-dotenv==1.2.4
pypdfium2==5.15.2
```

- [x] `backend/requirements-dev.txt`: `-r requirements.txt`, `pytest==9.2.0`, `httpx==0.29.0`.
- [x] `backend/pytest.ini`: section `[pytest]` with `testpaths = tests` and `pythonpath = .`
- [x] `backend/.env.example`: the single line `GEMINI_API_KEY=your-key-here`. Placeholder only.
- [x] `backend/app/defaults/rates.json` (placeholder prices in rupees, the only values the user can change):

```json
{
  "brick_per_nos": 8.0,
  "cement_per_bag": 400.0,
  "sand_per_m3": 1800.0,
  "aggregate_per_m3": 1600.0,
  "steel_per_kg": 65.0,
  "door_per_nos": 6000.0,
  "window_per_nos": 5000.0
}
```

- [x] `backend/app/defaults/norms.json` (fixed):

```json
{
  "bricks_per_m3": 500,
  "mortar_m3_per_m3_brickwork": 0.25,
  "mortar_cement_sand_ratio": [1, 6],
  "concrete_mix_ratio": [1, 1.5, 3],
  "dry_volume_factor_mortar": 1.33,
  "dry_volume_factor_concrete": 1.54,
  "cement_bag_m3": 0.0347,
  "steel_kg_per_m3_slab": 80
}
```

- [x] `backend/app/defaults/standard_sizes.json` (used when a size isn't written on the drawing):

```json
{
  "wall_external": {"material": "brick", "thickness_mm": 230, "height_mm": 3000},
  "wall_internal": {"material": "brick", "thickness_mm": 115, "height_mm": 3000},
  "door": {"width_mm": 900, "height_mm": 2100},
  "window": {"width_mm": 1200, "height_mm": 1200},
  "slab": {"thickness_mm": 125}
}
```

- [x] `backend/app/config.py`: load `backend/.env` with `load_dotenv` (real environment variables win), then:

| Name | Value |
|---|---|
| `GEMMA_MODEL` | env `GEMMA_MODEL_OVERRIDE`, default `gemma-4-26b-a4b-it`; `RuntimeError` if it doesn't start with `gemma-` |
| `GEMINI_API_KEY` | env, default `""` |
| `ENABLE_THINKING` | env equals `true`, default off |
| `MAX_IMAGE_SIDE_PX` | `2000` |
| `BACKEND_DIR`, `LOG_DIR`, `DEFAULTS_DIR` | `backend/`, `backend/logs`, `backend/app/defaults` |
| `CORS_ORIGINS` | `["http://localhost:4200"]` plus env `FRONTEND_ORIGIN` if set (only matters for a separate browser frontend) |

- [x] Create the virtual environment (Windows shown; on macOS/Linux use `.venv/bin/python`), from `backend/`:

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
```

Below, `PY` means that environment's Python, by absolute path.

- [x] **Check**, from `backend/`: `PY -c "from app import config; print(config.GEMMA_MODEL)"` prints
  `gemma-4-26b-a4b-it`. With `GEMMA_MODEL_OVERRIDE=other-model` it raises `RuntimeError`.
- [x] Commit: `chore: project setup and defaults`

### Task 2: Data shapes (`schemas.py`)

**Produces:** the Pydantic v2 models below, used by every later task. `= x` is the default.

| Model | Fields |
|---|---|
| `DetectedLabel` (what Gemma saw for a tag) | `type: "wall"/"door"/"window"/"slab"`; optional, `None` by default: `wall_kind: "external"/"internal"`, `material`, `thickness_mm`, `height_mm`, `width_mm` |
| `LabelDef` (complete, used by calc) | same fields, plus `assumed: list[str] = []` (fields filled from standard sizes) |
| `Labels` | alias for `dict[str, LabelDef]` |
| `Rates` | the 7 floats in `rates.json`, all required, `extra="forbid"` |
| `Norms` | the fields in `norms.json`; the two ratios are `list[float]` |
| `WallItem` | `label`, `length_mm: float`, `source_text = ""`, `confidence = 1.0` (0–1), `sheet = None` |
| `OpeningItem` | `label`, `count: int` (≥ 0), `confidence`, `sheet` |
| `SlabItem` | `label`, optional `length_mm`, `width_mm`, `area_m2`, then `confidence`, `sheet` |
| `ExtractionResult` | `sheet_kind = "floor_plan"`, `summary = ""`, `scale_note = ""`, `labels: dict[str, DetectedLabel] = {}`, `walls`, `openings`, `slabs`, `warnings` (all `= []`) |
| `ReviewResult` | `decision = "kept"`, `notes: list[str] = []`, `reading: ExtractionResult` |
| `BoqItem` | `item`, `unit`, `qty`, `rate`, `amount` |
| `Boq` | `items: list[BoqItem]`, `breakdown: dict[str, float]`, `total_cost: float` |
| `Sheet` | `name`, `ok: bool`, `error = ""`, `kind = ""`, `summary = ""`, `steps: list[str] = []`, private `_reading: ExtractionResult / None` (used for merging, never sent) |
| `Project` | `extraction: ExtractionResult`, `labels: Labels`, `sheets: list[Sheet]` |
| `QuantitiesRequest` | `extraction`, `labels`, `rates: Rates` |

`sheet` is set by Python when merging; Gemma never writes it.

- [x] **Check**, from `backend/`: `PY -c "import app.schemas"` succeeds.
- [x] Commit: `feat: data shapes`

### Task 3: Quantity and cost engine (`calc.py`)

**Produces:** `NORMS: Norms` and
`compute_boq(extraction: ExtractionResult, labels: Labels, rates: Rates, norms: Norms = NORMS) -> Boq`. No API calls.

**Rules** (convert mm to m before any maths; skip items whose tag is unknown or of the wrong type):

1. Gross wall volume = Σ length × height × thickness.
2. Opening area = Σ width × height × count. Deduction = area × **the thickest wall type used in the project**.
   Net = max(0, gross − deduction).
3. Bricks = net × 500, rounded up.
4. Mortar: net × 0.25, × 1.33 for dry volume, split 1:6 into cement and sand.
5. Slab area = length × width; use `area_m2` only if either is missing. Volume = area × thickness.
   Concrete: × 1.54 for dry volume, split 1:1.5:3 into cement, sand, aggregate.
6. Steel = slab volume × 80 kg.
7. Add mortar and concrete cement in m³, divide by 0.0347, and round up to bags **once**. Sand is one merged line.
8. Round up with `math.ceil(round(x, 6))`, so float noise can't add a brick. Sand and aggregate: 3 decimals. Steel: 2.
9. Lines in this order, leaving out zero quantities: Bricks (nos), Cement (bags), Sand (m3), Aggregate (m3),
   Steel (kg), Doors (nos), Windows (nos). Amount = rounded qty × rate, 2 decimals. Total = sum of amounts.
10. Breakdown, 3 decimals: `brickwork_gross_m3`, `openings_deducted_m3` (what was really deducted: gross − net),
    `brickwork_m3`, `slab_area_m2`, `slab_concrete_m3`.

Read the numbers from `norms.json`; don't hard-code them.

- [x] **Write `tests/test_calc.py`** with default rates and these tags: W1 wall 230 thick, 3000 high; W2 wall
  115, 3000; D1 door 900×2100; D2 door 750×2100; WN1 window 1200×1200; S1 slab 125 thick.
  "Base walls" = W1 5000, W1 4000, W2 3000.

| Test | Input | Expected |
|---|---|---|
| `test_walls_only` | base walls | gross = net = 7.245; bricks 3623; cement 10; sand 2.065; no aggregate or steel |
| `test_openings_deduction` | base walls, D1×2, WN1×1 | deducted 1.2006 (±0.001); net 6.044 (±0.001); bricks 3023; doors 2; windows 1 |
| `test_wall_volume_never_negative` | W2 1000, D1×10 | net 0; deducted 0.345; no bricks |
| `test_slab` | S1 5000×4000 | area 20; volume 2.5; cement 21; sand 1.05; aggregate 2.1; steel 200 |
| `test_slab_uses_area_only_when_dimensions_missing` | S1 5000×4000 with `area_m2` 999; then S1 length only with `area_m2` 30 | area 20; then 30 |
| `test_full_boq_total` | base walls, D1×2, WN1×1, S1 5000×4000 | cement 29; sand 2.773; **total 74135.40** |
| `test_unknown_labels_are_ignored` | wall tagged X9; opening tagged W1 | no items; total 0 |

  How 74135.40 is made up: bricks 3023×8 = 24184; cement 29×400 = 11600; sand 2.773×1800 = 4991.40;
  aggregate 2.1×1600 = 3360; steel 200×65 = 13000; doors 2×6000 = 12000; windows 1×5000 = 5000.

- [x] Implement `calc.py`.
- [x] **Check**, from `backend/`: `PY -m pytest tests/test_calc.py -q` → 7 passed.
- [x] Commit: `feat: quantity and cost engine`

### Task 4: Tags and merging (`labels.py`)

**Produces:** `load_standard_sizes() -> dict`;
`merge_sheets(sheets: list[tuple[str, ExtractionResult]]) -> ExtractionResult`;
`resolve_labels(extraction, standard_sizes: dict | None = None) -> Labels`.

**`merge_sheets`**
- Join all walls, openings and slabs. Give each copy `sheet=name` using `model_copy`, so cached readings never change.
- Join warnings, prefixed `"<name>: "` only when there is more than one sheet. Join distinct scale notes with `"; "`.
- Tags: the first sheet to describe a tag wins; its empty fields are filled from later sheets. This is how a door
  schedule supplies sizes for the plan. If the types disagree, add a warning.

**`resolve_labels`**
- Cover every tag in `extraction.labels` and every tag used in walls, openings or slabs.
- Undescribed tag: in walls → wall; in slabs → slab; otherwise starts with "D" → door, else window. Add `"type"` to `assumed`.
- Wall with no `wall_kind` → `external`; add `"wall_kind"` to `assumed`.
- Needed fields: wall = material, thickness, height; door/window = width, height; slab = thickness. Keep Gemma's
  value unless it is null, empty or 0; otherwise use the standard size and add the field name to `assumed`.

- [x] **Write `tests/test_labels.py`:**

| Test | Checks |
|---|---|
| `test_sizes_written_on_drawing_win_over_standard` | D1 given 1000×2400 keeps it; `assumed == []` |
| `test_missing_sizes_use_standard_and_are_marked` | external W1 → 230, assumed = material, thickness, height; internal W2 with 150 keeps 150 and gets height 3000 |
| `test_wall_without_kind_defaults_to_external` | W9 → external, 230, `wall_kind` in `assumed` |
| `test_tags_gemma_forgot_to_describe_are_guessed` | EXT in walls, D and WN in openings, S in slabs → wall, door, window, slab, each with `type` in `assumed` |
| `test_schedule_sheet_fills_sizes_for_plan_sheet` | `plan.jpg` (D1×2, no size, warning "blurry corner") + `schedule.jpg` (D1 750×2100) → width 750, opening's `sheet` is `plan.jpg`, warnings `["plan.jpg: blurry corner"]`, D1 `assumed == []` |

- [x] Implement `labels.py`.
- [x] **Check:** `PY -m pytest tests/test_labels.py -q` → 5 passed.
- [x] Commit: `feat: merge sheets and fill standard sizes`

### Task 5: Prompts and Gemma client (`prompts.py`, `gemma_client.py`)

**Produces:** `prompts.extraction_prompt() -> str`; `prompts.review_prompt(previous_json: str, problems: list[str]) -> str`;
`gemma_client.extract(image_bytes: bytes, use_cache: bool = True) -> ExtractionResult`;
`gemma_client.review(image_bytes, previous: ExtractionResult, problems: list[str]) -> ReviewResult`;
`gemma_client.timed_extract(image_bytes) -> tuple[ExtractionResult, float]` (uncached, with seconds).

- [x] **Create `prompts.py` with exactly this content.** The wording is what decides reading accuracy; don't rephrase it.

````python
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
````

- [x] **Create `gemma_client.py`:**
  1. **Client:** created once, on first use. Read the key from the environment *at call time*, then fall back to
     `config.GEMINI_API_KEY`, so a key added after startup works. No key → `RuntimeError` naming `GEMINI_API_KEY`
     and `backend/.env`.
  2. **Image:** `ImageOps.exif_transpose` (phone rotation) → RGB → shrink with LANCZOS to 2000 px on the long
     side, never enlarge → PNG, so thin text stays sharp.
  3. **Call:** contents `[image, prompt]`, `temperature=0`, `response_mime_type="application/json"`, plus
     `ThinkingConfig(thinking_level="high")` if `ENABLE_THINKING`.
  4. **Busy servers** (`errors.ServerError`, 5xx): wait 5, 15, then 30 s between tries, then raise. The free
     endpoint is often busy, so this is essential.
  5. **`errors.ClientError` with code 400** while JSON mode or thinking is on: switch both off for the rest of the
     process and call again with the prompt alone. For a 429, wait as long as the API asks (at most 65 s, 4 times;
     not for a daily limit). Raise other client errors.
  6. **Parse:** strip code fences, keep the text from the first `{` or `[` to the last `}` or `]`, `json.loads`,
     `model_validate`. If invalid, ask once more with the error (first 1000 characters) appended. Invalid twice → `ValueError`.
  7. **Log** every raw reply to `backend/logs/<timestamp>_<kind>_attempt<n>.txt`. Never log the key.
  8. **Cache** `extract` results by SHA-256 of the image bytes.
- [x] **Check without a key**, from `backend/`:

```
PY -c "from app.prompts import extraction_prompt as e, review_prompt as r; assert 'STEP 5 - SUMMARY' in e(); assert '1. x' in r('{}', ['x'])"
PY -c "from app.gemma_client import strip_to_json as s; assert s('Sure: {\"a\":1} done') == '{\"a\":1}'"
```

- [x] Commit: `feat: Gemma prompts and client`

### Task 6: The agent loop (`agent.py`)

**Consumes:** `gemma_client.extract` and `gemma_client.review`. Call them as `gemma_client.x`, so tests can replace them.
**Produces:** `check_sheet(ex: ExtractionResult) -> list[str]`;
`read_sheet(image: bytes, review: bool = True) -> tuple[ExtractionResult, list[str]]` (reading, step log); `_cache`.

**`check_sheet`** returns plain-language problems:
- Not a floor plan (`"floor"` not in `sheet_kind`) and no walls → no checks, return `[]`.
- Floor plan with no walls → a problem.
- A tag is used but not described → `Tag D9 is used but you did not say what it is (...)`.
- A wall outside 100 mm–100 m → a problem quoting the text and the value (`4.5 mm`).
- With exactly one slab that has length and width: walls not marked internal should add up to 2 × (L + W) within
  **12%**. If not, a problem giving both numbers (`has a perimeter of 30.00 m`). This catches missed and
  double-counted walls.
- A wall tag without inside/outside, or a wall or slab tag counted as an opening → a problem.
- Confidence below **0.5** → a problem; list at most 5 of these.

**`read_sheet`** (at most one re-look, because a call can take minutes):
1. **Read:** `extract`, then log `Read: Gemma read a floor plan with N wall segments, ... (S s).`
2. **Check:** log `Check: no problems found.` or `Check: N problem(s): a | b`.
3. **Re-look**, only if there are problems and `review` is true: call `gemma_client.review`.
   - Gemma says `fixed` and the new reading has no more problems than before → use it. Log
     `Re-look: Gemma corrected its reading ...`, then `Verify: no problems left.` or `Verify: N problem(s) left.`
   - `fixed` but with more problems → keep the first reading; the log says `more problems`.
   - `kept` → keep the first reading and log Gemma's notes.
   - Any exception → keep the first reading; log `Re-look skipped (<error>); the first reading is used.`
   - Keep the first summary if the new one is empty. Add each note to the warnings as `Gemma: <note>`.
   - With `review` false, log `Re-look: turned off; the problems are listed as warnings.`
4. Add remaining problems to the warnings as `Check: <problem>`. Cache by (image SHA-256, `review`). Use
   `model_copy`; never change a cached reading.

- [x] **Write `tests/test_agent.py`** with a fake Gemma and `_cache` cleared before each test. GOOD = outer W1 walls
  9000, 6000, 9000, 6000, inner W2 6000, slab S1 9000×6000. MISSED = GOOD without its first wall.

| Test | Checks |
|---|---|
| `test_checker_passes_a_consistent_plan` | `check_sheet(GOOD) == []` |
| `test_checker_finds_missing_wall_untyped_tag_and_bad_length` | MISSED + opening D9 + W2 of 4.5 mm → text contains `perimeter of 30.00 m`, `Tag D9`, `4.5 mm` |
| `test_schedule_sheet_is_not_checked` | schedule with only D1 → `[]` |
| `test_good_reading_needs_no_second_call` | `review` never called; last step `Check: no problems found.` |
| `test_agent_accepts_gemmas_fix` | MISSED, fix returns GOOD → one review call, 5 walls, warning `Gemma: Added the north wall.`, last step `Verify: no problems left.` |
| `test_agent_rejects_a_fix_that_is_worse` | fix adds undescribed D9 → no openings kept, last step contains `more problems`, a `Check:` warning exists |
| `test_failed_relook_keeps_first_reading` | review raises `503 UNAVAILABLE` → 4 walls, last step contains `503` |

- [x] Implement `agent.py`.
- [x] **Check:** `PY -m pytest tests/test_agent.py -q` → 7 passed.
- [x] Commit: `feat: agent loop with checker and re-look`

### Task 7: API (`main.py`) — `/read` was replaced by a job in Task 9

**Consumes:** `agent.read_sheet`, `merge_sheets`, `resolve_labels`, `compute_boq`. **Produces:** `app`, `load_default_rates()`.

| Route | Input | Output |
|---|---|---|
| `GET /health` | none | `{"ok": true, "model": GEMMA_MODEL}` |
| `GET /defaults` | none | `{"rates", "norms", "standard_sizes"}` |
| `POST /read` | multipart `files` (one or more), form `review` (default true) | `Project` |
| `POST /quantities` | JSON `QuantitiesRequest` | `Boq`; never calls Gemma |

- **One Gemma call per sheet**, 3 at a time (`ThreadPoolExecutor`). Each sheet keeps full resolution, one busy-server
  error loses one sheet and not the project, and sending the files again only re-reads the failed ones.
- A file starting with `%PDF` is a PDF: render each page with pypdfium2, long side 2000 px, as PNG, named
  `<file> p1`, `<file> p2`, and so on. Anything else is one image.
- Empty file → 400. File over 15 MB, or more than 30 sheets → 413. Missing API key (`RuntimeError`) → 500 with its message.
- A failed sheet → `Sheet(ok=False, error=<first 300 characters>)`, and the rest continue. All failed → 502.
- Make `/read` a plain `def`, so FastAPI runs it in a worker thread. Add `CORSMiddleware` with `CORS_ORIGINS`.

- [x] **Write `tests/test_api.py`** using `TestClient` and a fake `extract` that returns the Task 3 full example with no
  sizes written (W1 external, W2 internal) and raises `503 UNAVAILABLE` for the bytes `b"busy"`. The fake `review`
  answers `kept` with one note. Clear `agent._cache` before each test.

| Test | Checks |
|---|---|
| `test_health` | `ok` is true; model starts with `gemma-` |
| `test_one_image_then_rates_gives_hand_checked_total` | W2 thickness 115 and marked assumed; **total 74135.40** |
| `test_two_sheets_are_added_together` | 6 walls, from both sheet names; doors 4 |
| `test_pdf_pages_become_sheets` | 2-page PDF made with pypdfium2 → `set.pdf p1`, `set.pdf p2` |
| `test_one_failed_sheet_does_not_lose_the_others` | ok, failed with `503` in the error; the failing file alone → 502 |
| `test_quantities_after_user_edit` | W1 height set to 0 → total below 74135.40 |
| `test_norms_are_not_user_input` | `norms` inside rates → 422; empty rates → 422; `/defaults` shows 500 bricks per m³ |
| `test_each_sheet_has_summary_and_agent_log` | kind `floor_plan`; steps start Read, Check, Re-look; with `review=false` the last step starts `Re-look: turned off` |

- [x] Implement `main.py`.
- [x] **Check:** `PY -m pytest -q` → **27 passed**.
- [x] Commit: `feat: API routes`

### Task 8: Sample drawings and accuracy test (`scripts/`)

- [x] **`make_samples.py`** draws plans with Pillow and writes `<name>.truth.json` from the same data, so the truth can't
  be wrong. Coordinates are mm, y downwards, 0.12 px per mm, 1400 mm margin. A wall is
  `(x1, y1, x2, y2, tag, side for the dimension, side for the tag)`; an opening is `(wall index, position 0–1 along it, tag)`:

```python
PLANS = {
    "plan_v1": {
        "title": "FLOOR PLAN - REV 1",
        "unit": "mm",
        "walls": [
            (0, 0, 9000, 0, "W1", -1, 1),         # top
            (0, 6000, 9000, 6000, "W1", 1, -1),   # bottom
            (0, 0, 0, 6000, "W1", -1, 1),         # left
            (9000, 0, 9000, 6000, "W1", 1, -1),   # right
            (5000, 0, 5000, 6000, "W2", 1, -1),   # partition
        ],
        "openings": [(1, 0.3, "D1"), (4, 0.5, "D2"), (0, 0.25, "WN1"), (0, 0.75, "WN1"), (3, 0.5, "WN1")],
        "slab": ("S1", 9000, 6000),
    },
    "plan_v2": {  # v1 + a 3000 mm room added on the east side
        "title": "FLOOR PLAN - REV 2",
        "unit": "mm",
        "walls": [
            (0, 0, 9000, 0, "W1", -1, 1),
            (9000, 0, 12000, 0, "W1", -1, 1),
            (0, 6000, 9000, 6000, "W1", 1, -1),
            (9000, 6000, 12000, 6000, "W1", 1, -1),
            (0, 0, 0, 6000, "W1", -1, 1),
            (12000, 0, 12000, 6000, "W1", 1, -1),
            (5000, 0, 5000, 6000, "W2", 1, -1),
            (9000, 0, 9000, 6000, "W2", 1, -1),
        ],
        "openings": [(2, 0.3, "D1"), (6, 0.5, "D2"), (7, 0.5, "D2"),
                     (0, 0.25, "WN1"), (0, 0.75, "WN1"), (1, 0.5, "WN1"), (5, 0.5, "WN1")],
        "slab": ("S1", 12000, 6000),
    },
    "plan_v3": {  # three rooms, split top wall, an L-shaped internal wall
        "title": "FLOOR PLAN - 3 ROOM",
        "unit": "mm",
        "walls": [
            (0, 0, 4500, 0, "W1", -1, 1),
            (4500, 0, 10500, 0, "W1", -1, 1),
            (0, 7500, 10500, 7500, "W1", 1, -1),
            (0, 0, 0, 7500, "W1", -1, 1),
            (10500, 0, 10500, 7500, "W1", 1, -1),
            (4500, 0, 4500, 7500, "W2", 1, -1),
            (4500, 3500, 10500, 3500, "W2", 1, -1),
        ],
        "openings": [(2, 0.2, "D1"), (3, 0.7, "D1"), (5, 0.3, "D2"), (6, 0.6, "D2"),
                     (0, 0.5, "WN1"), (1, 0.5, "WN1"), (4, 0.25, "WN1"), (4, 0.75, "WN1")],
        "slab": ("S1", 10500, 7500),
    },
    "plan_v4": {  # dimensions written in metres, to test unit conversion
        "title": "FLOOR PLAN - METRIC (M)",
        "unit": "m",
        "walls": [
            (0, 0, 8400, 0, "W1", -1, 1),
            (0, 5600, 8400, 5600, "W1", 1, -1),
            (0, 0, 0, 5600, "W1", -1, 1),
            (8400, 0, 8400, 5600, "W1", 1, -1),
            (3600, 0, 3600, 5600, "W2", 1, -1),
        ],
        "openings": [(1, 0.6, "D1"), (4, 0.4, "D2"), (0, 0.7, "WN1"), (2, 0.5, "WN1")],
        "slab": ("S1", 8400, 5600),
    },
}
```

  - Draw a title with the unit; walls as thick black lines (W1 230, W2 115 mm); each opening as a white gap with
    three thin lines (window, 1200) or a leaf and swing arc (doors: D1 900, D2 750); boxed tags; and one dimension
    line with ticks and text per wall, rotated 90° for vertical walls. Add the note `SLAB S1: 9000 x 6000` at the bottom.
    Text is `9000`, or `8.40 m` when the unit is m.
  - Truth keys: `wall_segments`, `wall_length_mm_per_label`, `opening_counts`, `slabs`, `label_types`, `kind` (`cad` or `scan`).
  - Also write `plan_v1_scan.jpg` and `plan_v3_scan.jpg`: grey, rotated 1.5–3°, scaled to 80%, blurred 0.9, noisy,
    low contrast, JPEG quality 55, with a fixed random seed.
- [x] **`feasibility_test.py`** makes real Gemma calls on every image that has a truth file. Options: `--runs` (default 2),
  `--only <names>`, `--parallel` (default 4). It uses `timed_extract` and records errors without stopping.
  - A run passes if each wall tag's total length is within ±5%, every opening count is exact and every tag type
    (and inside/outside) is right. Also report exact dimensions read, slab area error, time, and whether runs agree.
  - Verdict from the first run of each `cad` sample: **GO** at 80% or more passing, else NO-GO; if any of those calls
    failed, ERROR and not a verdict. Write `FEASIBILITY.md` and `backend/logs/feasibility_results.json`.
- [x] **Check:** `PY scripts/make_samples.py` writes 6 images and 6 truth files. Open `plan_v1.png` and confirm tags and
  dimensions are readable. `plan_v1` truth: W1 30000, W2 6000; D1 1, D2 1, WN1 3; slab 9000×6000.
  `PY scripts/feasibility_test.py --help` works.
- [ ] **Only if a key is set:** `PY scripts/feasibility_test.py --only plan_v1 --runs 1`. Expect roughly 20–200 s per call.
- [x] Commit: `feat: sample drawings and accuracy test`

### Task 9: Reading as a background job

**Consumes:** `agent.read_sheet`, `merge_sheets`, `resolve_labels`.
**Produces:** `sheets.split(files) -> list[SheetImage]` (`name`, `data`); `sheets.save_preview(data) -> str`;
`sheets.get_preview(id) -> bytes | None`; `jobs.start(images, review) -> str`; `jobs.get(id) -> ReadJob | None`;
`gemma_client.check_key()`.

| Route | Output |
|---|---|
| `POST /read` (unchanged input) | 202 `{"job_id"}`. Bad files and a missing key still fail at once: 400, 413, 500 |
| `GET /jobs/{id}` | `ReadJob`: `status` (`running`/`done`/`failed`), `sheets: [{name, state, percent, activity, found}]` (state: `waiting`/`reading`/`done`/`failed`), `project`, `error`. Unknown id → 404 |
| `GET /images/{id}` | A sheet's preview as PNG, long side at most 1600 px. Unknown id → 404 |

- `Sheet` gains `image: str = ""`, the preview's id: random, so it can't be guessed.
- Same-named files become `photo.jpg`, `photo.jpg (2)`. A damaged PDF → 400 naming the file.
- Keep the newest 50 finished jobs and 200 previews; drop the oldest.
- All sheets failed → job `failed`, with the errors.
- If `frontend/dist/frontend/browser` exists (env `STATIC_DIR` overrides it), serve it at `/`, after the API routes.

- [x] Change `test_api.py` to start a job and poll it. Expected numbers stay the same. Add:
  `test_missing_key_fails_at_once`, `test_damaged_pdf_is_named`, `test_same_named_files_stay_apart`,
  `test_preview_image_is_served`, `test_unknown_job_is_404`, `test_progress_is_reported_per_sheet`.
- [x] Implement. **Check:** `PY -m pytest -q` → **33 passed**.
- [x] Commit: `feat: read drawings in a background job`

### Task 10: Angular frontend

**Look:** calm drafting-office colours and one signature element: the cost is set in a **title block**, the ruled box in
the corner of every engineering drawing. Everything else stays quiet. Font: Anek Latin (bundled, not from a CDN),
with tabular figures in tables.

| Token | Value | Use |
|---|---|---|
| `--film` | `#EEF3F4` | page background |
| `--ink` | `#12355B` | text, header, title block rules |
| `--teal` | `#1F6F8B` | buttons, links, focus |
| `--brick` | `#B5482F` | total cost |
| `--ochre` | `#E0A526` | "check this" marks, always with text or a symbol too |

- `store.ts` holds all state as signals. It polls the job every second and tolerates 5 failed polls in a row.
- After reading: drawing, summary and agent steps on the left; on the right tabs for walls, doors and windows, slabs
  (rows of the selected sheet) and tags (whole project). Rows can be added and deleted.
- Mark rows with confidence below 0.7, and sizes that were filled with standard values. Editing a size removes its mark.
- Rates are editable; empty counts as 0. **Calculate cost** starts pricing; after that every edit is re-priced
  (250 ms debounce, only the newest answer counts).
- "Take a photo" uses the phone's camera through a file input, and only shows on touch devices.
- Money uses Indian grouping: `1234567.5` → `₹12,34,567.50`.
- Works at 390 px wide, with the keyboard, and with reduced motion.

- [x] Tests (`npm test`): `rupees` formatting; the store builds the right `/quantities` payload after an edit; an
  edited size leaves `assumed`; hand-added rows get the text `(added by hand)`; a new reading clears old edits.
- [x] Implement. **Check:** `npm test` and `npm run build` pass; then read a sample in a browser, calculate, edit a
  length and see the total change.
- [x] Commit: `feat: Angular frontend`

### Task 11: Docker

- [x] `Dockerfile`: stage 1 `node:24-slim` runs `npm ci` and `npm run build`; stage 2 `python:3.13-slim` installs
  `requirements.txt`, copies `backend/app` and the built frontend, runs as a non-root user, one uvicorn worker, port 8000.
- [x] `.dockerignore`: `.env` files, environments, `node_modules`, builds, logs, tests, samples, `.git`.
- [x] **Check:** the image builds; `/health` answers; `/` serves the page; `/quantities` gives 74135.40; no `.env` in the image.
- [x] Commit: `feat: Docker image`

### Task 12: Docs and final check

- [x] `README.md`: what it does, the Gemma-only statement, running locally, Docker, tests, files, calculation rules, Azure steps.
- [x] **Final checks:** 33 backend tests; frontend tests and build; `git grep -in "gemini-" -- backend frontend/src` has
  no output; no `.env`, logs, `node_modules` or `dist` in git; clean status.
- [x] Commit: `docs: README for Angular and Docker`

---

### Task 13: Queue and one tab per drawing (replaces parts of Tasks 9 and 10)

- Every drawing is its own turn in the queue. `GET /jobs/{id}` has the drawings read so far in `project`, in the order
  they were finished, while the others are still being read. `status` is only `running` or `done`; each sheet has an
  `id` and an `error`. `POST /read` takes an optional `job_id` to add drawings.
- Busy servers, a short rate limit, or a lost connection: back to the queue, until the drawing is read or removed.
  A daily limit, a damaged file, or three rounds of unusable replies: failed, with the reason.
- At most 5 minutes per drawing (`READ_LIMIT_S`), counted from Gemma's first words. Waiting does not count.
  The second look gets at most 60 seconds of it (`RELOOK_LIMIT_S`); after that the first reading is used.
- `DELETE /jobs/{id}/sheets/{sheet_id}` cancels the running request.
- The queue stops when the page has not asked for 10 minutes.
- Page: a tab per drawing with its own confirmation, slides and bill, plus a bill for all calculated drawings. Rates
  and tags are shared. The user's edits stay when another drawing arrives.

### Task 14: Bill per file, PDF pages, add or start new

- `POST /pdf` returns `{"pages": n}`. `POST /read` takes `pages`: a JSON list with one list of page numbers per file,
  where `[]` means all pages. A page the PDF does not have gives a 400.
- Upload: a PDF with several pages offers "All pages" or "Only some pages" (`1-3, 5`). Wrong input is explained next to
  the field, and **Read drawings** stays disabled until it is corrected.
- Cost: **Bill for** offers all calculated drawings combined, or one file. A PDF with several pages also has a page
  field. A page that does not exist, was not read or is not calculated is explained, and the bill shown stays.
- Choosing files after everything is read asks: add to this calculation, or start a new one. A new one clears the
  drawings, corrections and bills only once new files are chosen. The rates stay.

---

## 5. After the run (needs a person)

1. **Accuracy:** add at least 5 phone photos of printed plans, 3 hand drawings and one 4–6 page PDF set, with truth files
   for the images. Run `python scripts/feasibility_test.py --parallel 2`. If it isn't a GO, read `backend/logs/`, adjust
   the prompt, and re-run the failures with `--only`.
2. **Check the PDF set in the app:** the schedule should fill the door sizes, and the elevation should add no walls.
3. **Prices and norms:** replace the placeholder prices, and check the norms against IS-code values.
4. **Deploy** to Azure Container Apps: push the image to a registry, create the app with external ingress on port 8000,
   **minimum and maximum replicas both 1**, and `GEMINI_API_KEY` as a secret. Test the camera on a phone.
5. **Before the demo:** read the demo drawings once, because every restart empties the cache. Record a backup video.

## 6. Known limits of this version

| Limit | What happens |
|---|---|
| Container restarts while reading | The job is lost; the user reads the drawings again |
| No login | Anyone with the address can use the app, and the API key's quota |
| Daily rate limit (429) | Not retried; the sheet is reported as failed. Short limits are waited out |
| Re-look fails because servers are busy | The first reading is cached, so reading again doesn't retry the re-look until a restart |
| Same floor uploaded twice | Counted twice; the user has to delete the rows |
