# Drawing Quantity & Cost Tool: Build Plan

> **For the agent building this:** start from an empty repo and work through Tasks 1–10 in order, in one run.
> Each task ends with a check and a commit. Tick the boxes as you go. With the superpowers skills
> installed, use `executing-plans`.

**Goal:** a web app where the user uploads a building's drawings (images and/or PDFs) or photographs one,
Gemma 4 reads them, and Python turns the reading into a Bill of Quantities (BOQ) with a cost in rupees.

**Architecture:** a FastAPI backend sends each sheet to Gemma in its own call, checks the reading, lets Gemma
re-look once if something is wrong, then merges all sheets into one project. Pure Python functions calculate
quantities and cost. A one-file Streamlit frontend starts that backend inside its own process, so there is
only one app to run and deploy.

**Tech stack:** Python 3.11+ (3.13 recommended), FastAPI, Pydantic v2, `google-genai`, Pillow, pypdfium2,
Streamlit, pandas, pytest.

**Context:** hackathon entry (HACKCEMBER 26, "Best Use of Gemma 4"), one developer. This file is the full
spec; no other document is needed.

---

## 1. What the user sees

1. **Drawings.** Upload several images/PDFs or take a photo, then press **Read drawings**. Nothing else is on
   the page until Gemma has answered. Each sheet then gets a card: thumbnail, kind of sheet, Gemma's summary,
   the agent's steps and a link to the image.
2. **Rates.** One table of prices, prefilled. Press **Calculate cost**.
3. **Results.** Left: everything Gemma read, editable. Right: total, BOQ, fixed building norms, breakdown.
   Any edit updates the cost at once, with no new Gemma call.

The user never sets up tags and never edits norms.

## 2. Global constraints (apply to every task)

- **Gemma only**, through the Gemini API (`google-genai`). Default model `gemma-4-31b-it`, fallback
  `gemma-4-26b-a4b-it`. No `gemini-*` model or other company's model anywhere; breaking this disqualifies the entry.
- The model name is set in one place, `GEMMA_MODEL` in `backend/app/config.py`. The app refuses to start if it
  doesn't begin with `gemma-`.
- **Gemma reads, Python calculates.** Gemma never returns an area, volume, quantity or cost it worked out itself.
- Lengths come from dimension text written on the drawing, never from measuring pixels.
- `GEMINI_API_KEY` lives only in `backend/.env` (gitignored) or Streamlit secrets. Never commit it, print it or
  send it to the browser.
- Norms are fixed. A request that contains norms is rejected with 422.
- Limits: 15 MB per file, 30 sheets per request, 3 Gemma calls at a time, image long side at most 2000 px.
- No database. Caches are in memory and disappear on restart.
- Automated tests never call the real API.

## 3. Rules for the single run

- Don't stop to ask questions: every decision is in this file. For anything small it leaves open, take the
  simplest option and list it in the final report.
- Write each task's tests first, see them fail, then implement. Don't start a task while the previous one fails.
- Never change an expected number in a test to make it pass. The numbers are worked out by hand; fix the code.
- **If there is no `GEMINI_API_KEY`:** finish Tasks 1–10 anyway (nothing in them needs it) and report that
  live reading is untested.
- Section 5 needs a person (key, real photos, deployment). Don't attempt or fake it; list it as remaining.

### Files to create

```
.gitignore   README.md
.streamlit/config.toml              static file serving (used when run from the repo root / deployed)
.devcontainer/devcontainer.json     optional Codespaces setup
backend/
  requirements.txt   pytest.ini   .env.example
  app/
    config.py        model name, key, paths, limits
    schemas.py       all JSON shapes
    calc.py          quantities + cost (pure)
    labels.py        merge sheets, fill standard sizes (pure)
    prompts.py       the two Gemma prompts
    gemma_client.py  every Gemma call: image prep, retries, JSON parsing, cache, logs
    agent.py         read -> check -> re-look -> verify
    main.py          4 HTTP routes, PDF splitting, parallel sheets
    defaults/        rates.json  norms.json  standard_sizes.json
  tests/             test_calc.py  test_labels.py  test_agent.py  test_api.py
  scripts/           make_samples.py  feasibility_test.py
  samples/           generated drawings + *.truth.json
frontend_streamlit/
  streamlit_app.py   requirements.txt   .streamlit/config.toml
```

`app/` has no `__init__.py`; `pytest.ini` sets the path. Never name the Streamlit file `app.py`: `import app`
would then find it instead of the backend package.

---

## 4. Tasks

### Task 1: Project setup

**Produces:** `config.GEMMA_MODEL`, `GEMINI_API_KEY`, `ENABLE_THINKING`, `MAX_IMAGE_SIDE_PX`, `BACKEND_DIR`,
`LOG_DIR`, `DEFAULTS_DIR`, `CORS_ORIGINS`.

- [ ] `git init` if needed. `.gitignore`: `__pycache__/`, `.pytest_cache/`, `backend/.venv/`, `backend/.env`,
  `backend/logs/`, `frontend_streamlit/.venv/`, `frontend_streamlit/static/sheets/`.
- [ ] `backend/requirements.txt`:

```
fastapi==0.165.1
uvicorn[standard]==0.55.0
pydantic==2.14.4
google-genai==3.7.0
pillow==13.0.0
python-multipart==0.0.34
python-dotenv==1.2.4
pytest==9.2.0
httpx==0.29.0
pypdfium2==5.15.2
```

- [ ] `frontend_streamlit/requirements.txt` (includes the backend packages, because the backend runs inside the app):

```
streamlit==1.68.0
requests==2.34.2
pandas==3.1.2
# backend (runs inside the Streamlit app when API_URL is not set)
fastapi==0.165.1
uvicorn==0.55.0
pydantic==2.14.4
google-genai==3.7.0
pillow==13.0.0
python-multipart==0.0.34
python-dotenv==1.2.4
pypdfium2==5.15.2
```

- [ ] `backend/pytest.ini`: section `[pytest]` with `testpaths = tests` and `pythonpath = .`
- [ ] `backend/.env.example`: the single line `GEMINI_API_KEY=your-key-here`. Placeholder only.
- [ ] The same `config.toml` in both `.streamlit/` and `frontend_streamlit/.streamlit/`: section `[server]` with
  `enableStaticServing = true`.
- [ ] `backend/app/defaults/rates.json` (placeholder prices in rupees, the only values the user can change):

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

- [ ] `backend/app/defaults/norms.json` (fixed):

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

- [ ] `backend/app/defaults/standard_sizes.json` (used when a size isn't written on the drawing):

```json
{
  "wall_external": {"material": "brick", "thickness_mm": 230, "height_mm": 3000},
  "wall_internal": {"material": "brick", "thickness_mm": 115, "height_mm": 3000},
  "door": {"width_mm": 900, "height_mm": 2100},
  "window": {"width_mm": 1200, "height_mm": 1200},
  "slab": {"thickness_mm": 125}
}
```

- [ ] `backend/app/config.py`: load `backend/.env` with `load_dotenv` (real environment variables win), then:

| Name | Value |
|---|---|
| `GEMMA_MODEL` | env `GEMMA_MODEL_OVERRIDE`, default `gemma-4-31b-it`; `RuntimeError` if it doesn't start with `gemma-` |
| `GEMINI_API_KEY` | env, default `""` |
| `ENABLE_THINKING` | env equals `true`, default off |
| `MAX_IMAGE_SIDE_PX` | `2000` |
| `BACKEND_DIR`, `LOG_DIR`, `DEFAULTS_DIR` | `backend/`, `backend/logs`, `backend/app/defaults` |
| `CORS_ORIGINS` | `["http://localhost:5173"]` plus env `FRONTEND_ORIGIN` if set (only matters for a separate browser frontend) |

- [ ] Create one virtual environment for everything (Windows shown; on macOS/Linux use `.venv/bin/python`):

```
python -m venv frontend_streamlit/.venv
frontend_streamlit/.venv/Scripts/python -m pip install -r backend/requirements.txt -r frontend_streamlit/requirements.txt
```

Below, `PY` means that environment's Python, by absolute path.

- [ ] **Check**, from `backend/`: `PY -c "from app import config; print(config.GEMMA_MODEL)"` prints
  `gemma-4-31b-it`. With `GEMMA_MODEL_OVERRIDE=other-model` it raises `RuntimeError`.
- [ ] Commit: `chore: project setup and defaults`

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

- [ ] **Check**, from `backend/`: `PY -c "import app.schemas"` succeeds.
- [ ] Commit: `feat: data shapes`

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

- [ ] **Write `tests/test_calc.py`** with default rates and these tags: W1 wall 230 thick, 3000 high; W2 wall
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

- [ ] Implement `calc.py`.
- [ ] **Check**, from `backend/`: `PY -m pytest tests/test_calc.py -q` → 7 passed.
- [ ] Commit: `feat: quantity and cost engine`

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

- [ ] **Write `tests/test_labels.py`:**

| Test | Checks |
|---|---|
| `test_sizes_written_on_drawing_win_over_standard` | D1 given 1000×2400 keeps it; `assumed == []` |
| `test_missing_sizes_use_standard_and_are_marked` | external W1 → 230, assumed = material, thickness, height; internal W2 with 150 keeps 150 and gets height 3000 |
| `test_wall_without_kind_defaults_to_external` | W9 → external, 230, `wall_kind` in `assumed` |
| `test_tags_gemma_forgot_to_describe_are_guessed` | EXT in walls, D and WN in openings, S in slabs → wall, door, window, slab, each with `type` in `assumed` |
| `test_schedule_sheet_fills_sizes_for_plan_sheet` | `plan.jpg` (D1×2, no size, warning "blurry corner") + `schedule.jpg` (D1 750×2100) → width 750, opening's `sheet` is `plan.jpg`, warnings `["plan.jpg: blurry corner"]`, D1 `assumed == []` |

- [ ] Implement `labels.py`.
- [ ] **Check:** `PY -m pytest tests/test_labels.py -q` → 5 passed.
- [ ] Commit: `feat: merge sheets and fill standard sizes`

### Task 5: Prompts and Gemma client (`prompts.py`, `gemma_client.py`)

**Produces:** `prompts.extraction_prompt() -> str`; `prompts.review_prompt(previous_json: str, problems: list[str]) -> str`;
`gemma_client.extract(image_bytes: bytes, use_cache: bool = True) -> ExtractionResult`;
`gemma_client.review(image_bytes, previous: ExtractionResult, problems: list[str]) -> ReviewResult`;
`gemma_client.timed_extract(image_bytes) -> tuple[ExtractionResult, float]` (uncached, with seconds).

- [ ] **Create `prompts.py` with exactly this content.** The wording is what decides reading accuracy; don't rephrase it.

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
    for walls inside the building.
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
  - If no dimension text is readable for a segment, leave it out and add a warning
    saying which wall it was.

STEP 3 - DOORS and WINDOWS. Count how many times each door/window tag appears.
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

- [ ] **Create `gemma_client.py`:**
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
     process and call again with the prompt alone. Raise other client errors.
  6. **Parse:** strip code fences, keep the text from the first `{` or `[` to the last `}` or `]`, `json.loads`,
     `model_validate`. If invalid, ask once more with the error (first 1000 characters) appended. Invalid twice → `ValueError`.
  7. **Log** every raw reply to `backend/logs/<timestamp>_<kind>_attempt<n>.txt`. Never log the key.
  8. **Cache** `extract` results by SHA-256 of the image bytes.
- [ ] **Check without a key**, from `backend/`:

```
PY -c "from app.prompts import extraction_prompt as e, review_prompt as r; assert 'STEP 5 - SUMMARY' in e(); assert '1. x' in r('{}', ['x'])"
PY -c "from app.gemma_client import strip_to_json as s; assert s('Sure: {\"a\":1} done') == '{\"a\":1}'"
```

- [ ] Commit: `feat: Gemma prompts and client`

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

- [ ] **Write `tests/test_agent.py`** with a fake Gemma and `_cache` cleared before each test. GOOD = outer W1 walls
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

- [ ] Implement `agent.py`.
- [ ] **Check:** `PY -m pytest tests/test_agent.py -q` → 7 passed.
- [ ] Commit: `feat: agent loop with checker and re-look`

### Task 7: API (`main.py`)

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

- [ ] **Write `tests/test_api.py`** using `TestClient` and a fake `extract` that returns the Task 3 full example with no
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

- [ ] Implement `main.py`.
- [ ] **Check:** `PY -m pytest -q` → **27 passed**.
- [ ] Commit: `feat: API routes`

### Task 8: Sample drawings and accuracy test (`scripts/`)

- [ ] **`make_samples.py`** draws plans with Pillow and writes `<name>.truth.json` from the same data, so the truth can't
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
- [ ] **`feasibility_test.py`** makes real Gemma calls on every image that has a truth file. Options: `--runs` (default 2),
  `--only <names>`, `--parallel` (default 4). It uses `timed_extract` and records errors without stopping.
  - A run passes if each wall tag's total length is within ±5%, every opening count is exact and every tag type
    (and inside/outside) is right. Also report exact dimensions read, slab area error, time, and whether runs agree.
  - Verdict from the first run of each `cad` sample: **GO** at 80% or more passing, else NO-GO; if any of those calls
    failed, ERROR and not a verdict. Write `FEASIBILITY.md` and `backend/logs/feasibility_results.json`.
- [ ] **Check:** `PY scripts/make_samples.py` writes 6 images and 6 truth files. Open `plan_v1.png` and confirm tags and
  dimensions are readable. `plan_v1` truth: W1 30000, W2 6000; D1 1, D2 1, WN1 3; slab 9000×6000.
  `PY scripts/feasibility_test.py --help` works.
- [ ] **Only if a key is set:** `PY scripts/feasibility_test.py --only plan_v1 --runs 1`. Expect roughly 20–200 s per call.
- [ ] Commit: `feat: sample drawings and accuracy test`

### Task 9: Frontend (`frontend_streamlit/streamlit_app.py`)

**Consumes:** the Task 7 routes, over HTTP only. One page, `layout="wide"`, title `Drawing quantity & cost`.

**Startup**
- On every run, copy `GEMINI_API_KEY` from `st.secrets` (top level or inside any section) to the environment. Ignore a
  missing secrets file.
- If env `API_URL` is set, use that backend. Otherwise a `@st.cache_resource` function puts `backend/` on `sys.path`, runs
  `uvicorn.run(app)` in a daemon thread on `127.0.0.1:8765`, and waits up to 10 s for `/health`.
- Load `/defaults` (cached). Show the backend's `detail` text for errors, and a clear message if it can't be reached.

**Step 1, drawings**
- `st.segmented_control`: "Upload files" (`st.file_uploader`, multiple, png/jpg/jpeg/pdf) or "Take a photo" (`st.camera_input`).
- Toggle, on by default: "Let Gemma double-check sheets that look wrong" → the `review` field.
- **Read drawings**: primary, `key="read"`, disabled with no files. Post to `/read` with a 1800 s timeout inside a spinner
  that says to allow 1–3 min per 3 sheets. Store `project`, and add 1 to `version`, which is part of every results
  editor's key so old edits don't carry over.
- `st.stop()` until there is a project. Then show "Read X of Y sheets: T tags, W wall segments"; failed sheets with
  their errors and how to retry; and Gemma's notes in a collapsed expander.
- **"What Gemma saw, sheet by sheet":** a card per sheet with thumbnail, kind, summary, an "Agent steps" expander and a
  source link. Save each sheet to `frontend_streamlit/static/sheets/<first 24 characters of its SHA-256>.<png|jpg>`
  (PDF pages rendered at 1600 px), served at `/app/static/sheets/...`. Anyone with a link can open the image, but the
  names can't be guessed.

**Step 2, rates**
- One `st.data_editor` with item and rate, prefilled; only the rate can be edited. Empty counts as 0.
- **Calculate cost**, `key="calculate"`, sets `priced`. `st.stop()` until then; after that, rate edits apply at once.

**Step 3, results** (columns 3:2)
- Left, "What Gemma read": the tag table (type and inside/outside as dropdowns, sizes editable, "check" = the `assumed`
  fields), then Walls, Doors & windows and Slabs with addable rows, a tag dropdown, ⚠ when confidence is below 0.7, and
  read-only text on drawing, sheet, confidence and an "open image" link.
- Right: total as `st.metric`, BOQ table, "Building norms used" (read-only, ratios as `1:6`), and "How it was
  calculated" with the breakdown.
- Rebuild the payload from the edited tables on every rerun and post it to `/quantities` through an `@st.cache_data`
  function keyed by the JSON text.
- Turn NaN into `None`. Hand-added rows: skip if there is no tag, length 0 if empty, text `(added by hand)`, confidence 1,
  `count` as int. Never write an editor's output back into its own input.
- Indian money format, hand-written: `1234567.5` → `₹12,34,567.50`. Give every table an `alt` text.

- [ ] Implement `streamlit_app.py`.
- [ ] **Check without Gemma.** Save this **outside the repo** as `ui_check.py`; it loads a ready-made project and runs the
  real page and backend. Port 8765 must be free.

```python
import sys
from streamlit.testing.v1 import AppTest
at = AppTest.from_file(sys.argv[1], default_timeout=60).run()
assert not at.exception, at.exception
assert at.title[0].value == "Drawing quantity & cost"
assert len(at.metric) == 0 and not at.subheader[1:], "nothing after step 1 before reading"
size = lambda **k: {"assumed": [], **k}
w = lambda l, n: {"label": l, "length_mm": n, "source_text": str(n), "confidence": 0.9, "sheet": "p.png"}
at.session_state["project"] = {
  "extraction": {"scale_note": "", "labels": {}, "warnings": [], "walls": [w("W1",5000), w("W1",4000), w("W2",3000)],
    "openings": [{"label":"D1","count":2,"confidence":.9,"sheet":"p.png"},{"label":"WN1","count":1,"confidence":.9,"sheet":"p.png"}],
    "slabs": [{"label":"S1","length_mm":5000,"width_mm":4000,"area_m2":None,"confidence":.9,"sheet":"p.png"}]},
  "labels": {"W1": size(type="wall",wall_kind="external",material="brick",thickness_mm=230,height_mm=3000),
    "W2": size(type="wall",wall_kind="internal",material="brick",thickness_mm=115,height_mm=3000),
    "D1": size(type="door",width_mm=900,height_mm=2100), "WN1": size(type="window",width_mm=1200,height_mm=1200),
    "S1": size(type="slab",thickness_mm=125)},
  "sheets": [{"name":"p.png","ok":True,"error":"","kind":"floor_plan","summary":"Test.","steps":["Read: x"]}]}
at.session_state["version"] = 1
at.run(); assert not at.exception, at.exception
assert len(at.metric) == 0, "no cost before Calculate"
at.button(key="calculate").click().run()
assert not at.exception, at.exception
print(at.metric[0].value); assert at.metric[0].value == "₹74,135.40"
print("UI OK")
```

  Run `PY ui_check.py <path to streamlit_app.py>` with `PYTHONIOENCODING=utf-8` → prints `₹74,135.40` and `UI OK`.
  "Missing ScriptRunContext" warnings are harmless.

- [ ] **Look at it:** `PY -m streamlit run streamlit_app.py` from `frontend_streamlit/`, open http://localhost:8501, confirm
  the page shows only step 1, then stop the server. With a key, read `plan_v1.png`, calculate, edit one length and see the total change.
- [ ] Commit: `feat: Streamlit frontend`

### Task 10: Docs and final check

- [ ] `README.md`: what it does, the Gemma-only statement, running locally (copy `.env.example` to `.env`, install,
  `streamlit run streamlit_app.py`), running the backend separately with `API_URL`, tests, a table of what each file
  does, the calculation rules, and the deployment steps from section 5.
- [ ] `.devcontainer/devcontainer.json`: image `mcr.microsoft.com/devcontainers/python:1-3.13-bookworm`; install
  `frontend_streamlit/requirements.txt`; start `streamlit run frontend_streamlit/streamlit_app.py`; forward port 8501.
- [ ] **Final checks:**

| Check | Expected |
|---|---|
| `PY -m pytest -q` from `backend/` | 27 passed |
| `ui_check.py` | `₹74,135.40`, `UI OK` |
| `git grep -in "gemini-" -- backend` | no output |
| `git ls-files` | no `backend/.env`, no logs, no `static/sheets` |
| `git status --short` | clean after the last commit |

- [ ] Commit: `docs: README and dev container`
- [ ] **Final report:** what was built, the check results, any choices made, and what in section 5 remains. If live
  Gemma reading wasn't run, say so plainly.

---

## 5. After the run (needs a person)

1. **Key:** put the real key in `backend/.env`.
2. **Accuracy:** add at least 5 phone photos of printed plans, 3 hand drawings and one 4–6 page PDF set (two floor
   plans, a door/window schedule, an elevation). Write a truth file for each image; check the PDF set in the app. Run
   `python scripts/feasibility_test.py --parallel 2`. If it isn't a GO, read `backend/logs/`, adjust the prompt, and re-run the failures with `--only`.
3. **Check the PDF set in the app:** the schedule should fill the door sizes, and the elevation should add no walls.
4. **Prices and norms:** replace the placeholder prices with current local ones, and check the norms against IS-code values.
5. **Deploy** on Streamlit Community Cloud (free, and https, which the phone camera needs): push to GitHub → share.streamlit.io →
   Create app → branch `main`, main file `frontend_streamlit/streamlit_app.py`, Python 3.13 → Secrets:
   `GEMINI_API_KEY = "..."`. Don't set `API_URL`. Test the camera on a phone.
6. **Before the demo:** open the app (it sleeps when unused) and read the demo drawings once, because every restart
   empties the cache. Record a backup video.

## 6. Known limits of this version

Accepted for now. Don't fix them during the run; they are the first things to improve afterwards.

| Limit | What happens |
|---|---|
| Two files with the same name (common with phone photos) | Both are counted, but rows and cards show the same name and link to only one of the images |
| Damaged PDF | The whole request fails with a plain 500, not a per-sheet error |
| Rate limit (429) | Not retried automatically, unlike 5xx; the sheet is reported as failed and can be re-sent |
| Re-look fails because servers are busy | The first reading is cached, so reading again doesn't retry the re-look until a restart |
| Same floor uploaded twice | Counted twice; the user has to delete the rows |
