# QuantPlan: Update 1 - work modules chosen by Gemma

> **For the agent building this:** `plan.md` describes the app as it is today (Tasks 1-14, all done). This file holds
> only what changes. Read `plan.md` first for the constraints and conventions; they all still apply, except where the
> table in section 2 says otherwise. Task numbers continue at 15.

## 1. Why

An experienced engineer expects roughly ₹6-6.5 lakh of materials, wiring included, for plans like the samples. The app
says ₹2.0-2.8 lakh. The arithmetic is right, but the bill prices only walls, one slab, doors and windows. Foundation,
plinth, beams, lintels, plaster, tiles, paint and wiring are missing.

**After this update:**

1. Every kind of work is its own Python module.
2. For each drawing, Gemma decides which modules that drawing needs and says why.
3. Python checks Gemma's choice, runs the modules and prices the materials.
4. Every drawing gets its own bill. The combined total is the sum of those bills.

**Never tune the result towards ₹6 lakh.** The cost must follow from each drawing. A small plan must cost less.

## 2. What this replaces in plan.md

| plan.md | Now |
|---|---|
| Task 3, rule 2: openings deducted at the thickest wall | Deducted at the thickness of the wall they sit in; the thickest wall only if that is unknown |
| Task 5: "don't rephrase" the extraction prompt | Still true. Only add the text given in Task 17 |
| Section 1: the user never edits norms | Still true. The new **assumed sizes** (foundation depth and so on) are a separate, editable set |
| Tasks 13-14: one combined calculation for all drawings | One calculation per drawing, then added up |
| "Gemma reads, Python calculates" | Gemma reads **and chooses the work**; Python still does every calculation |

Every uploaded image is an independent plan. Don't look for duplicates or revisions: the same image uploaded twice is
counted twice, on purpose.

**Materials only:** no labour, contractor's profit or added GST anywhere. The page must say so.

## 3. Order of work, and where to stop

Before starting: `git tag before-update-1`, so there is always a working version to demo.

| Stage | Tasks | If time runs out here |
|---|---|---|
| A | 15, 16 | Correct costs through the API, modules chosen by rules |
| B | 17, 18 | Gemma chooses the modules. This is the main story for "Best Use of Gemma" |
| C | 19 | The page shows it. **Don't demo without this** |
| D | 20, 21 | Tags per file; docs |

Keep all existing tests passing after every task. Commit after every task.

---

## Task 15: Data shapes and defaults

**`schemas.py`**

- `LabelType` gets `"column"`. For a column, `width_mm` × `thickness_mm` is its cross-section.
- `ModuleName` = Literal of: `brickwork`, `slab`, `doors_windows`, `column`, `foundation`, `plinth_beam`,
  `ground_floor`, `lintel`, `roof_beam`, `plaster`, `floor_tiles`, `wall_finish`, `wiring`.
- `OpeningItem` gets `wall: str | None = None`, the tag of the wall it sits in.
- New `ColumnItem`: `label`, `count: int` (≥ 0), `confidence`, `sheet`.
- New `RoomItem`: `name: str = ""`, `confidence`, `sheet`.
- `ExtractionResult` gets `floor_level: "ground"/"upper"/"unknown" = "unknown"`, `columns = []`, `rooms = []`,
  `electrical_points: int | None = None`.
- New `ModuleChoice`: `name: ModuleName`, `use: bool`, `reason: str = ""`, `chosen_by: "gemma"/"rule"`.
- `Sheet` gets `work: list[ModuleChoice] = []`, `floor_level` and `electrical_points`.
- New `Assumptions` (`extra="forbid"`): the fields of `assumptions.json`. All numbers ≥ 0.
- `Rates` gets the 8 new prices below. All rates become `Field(ge=0)`, and `WallItem.length_mm` becomes `Field(ge=0)`.
- `QuantitiesRequest` gets `modules: list[ModuleName] | None = None` and `assumptions: Assumptions | None = None`.
- `Boq` gets `works: list[WorkItem] = []`. `WorkItem`: `module`, `group`, `measure: float`, `unit`, `amount: float`.

**`labels.py`:** columns take part in merging and in guessing types. Needed fields of a column: `width_mm`,
`thickness_mm`, `height_mm`. Rooms are merged like walls. In `check_sheet`, a column tag counted as an opening is a problem.

**`defaults/standard_sizes.json`:** add `"column": {"width_mm": 230, "thickness_mm": 300, "height_mm": 3000}`.

**`defaults/rates.json`:** add (placeholders, like the existing prices):

```json
"filling_per_m3": 500.0,
"tile_per_m2": 500.0,
"paint_per_m2": 60.0,
"whitewash_per_m2": 7.0,
"wire_per_m": 20.0,
"conduit_per_m": 25.0,
"point_fittings_per_nos": 150.0,
"distribution_board_per_nos": 2500.0
```

**`defaults/norms.json`** (fixed): add

```json
"lean_concrete_mix_ratio": [1, 4, 8],
"steel_kg_per_m3_plinth_beam": 100,
"steel_kg_per_m3_lintel": 80,
"steel_kg_per_m3_roof_beam": 120,
"steel_kg_per_m3_column": 150,
"steel_kg_per_m3_column_footing": 80
```

**`defaults/assumptions.json`** (new; the user can edit these):

```json
{
  "footing_width_external_mm": 900,
  "footing_width_internal_mm": 600,
  "footing_thickness_mm": 150,
  "foundation_depth_mm": 900,
  "foundation_wall_external_mm": 400,
  "foundation_wall_internal_mm": 230,
  "plinth_height_mm": 450,
  "plinth_beam_width_mm": 230,
  "plinth_beam_depth_mm": 200,
  "floor_concrete_mm": 100,
  "lintel_depth_mm": 150,
  "lintel_bearing_mm": 150,
  "roof_beam_width_mm": 230,
  "roof_beam_depth_mm": 300,
  "column_footing_side_mm": 1000,
  "column_footing_thickness_mm": 300,
  "plaster_mm": 12,
  "tile_bedding_mm": 25,
  "skirting_height_mm": 100,
  "wall_finish": "paint",
  "points_per_room": 6,
  "wire_run_m": 8,
  "wires_per_point": 3,
  "wastage_percent": 5,
  "tile_wastage_percent": 8
}
```

`wall_finish` is `"paint"` (putty, primer and paint), `"whitewash"` or `"none"`. `foundation_depth_mm` runs from the
ground to the underside of the footing. These values are assumptions, to be confirmed by an engineer: see section 5.

- [ ] `GET /defaults` also returns `assumptions`.
- [ ] **Check:** all existing tests pass.
- [ ] Commit: `feat: data shapes for work modules`

## Task 16: The work modules (`modules.py`, `calc.py`)

**Produces:** `modules.py`, with one pure function per module that returns its measure and **unrounded** materials; and
`compute_boq(extraction, labels, rates, norms=NORMS, modules=None, assumptions=None)`.

**`modules=None` keeps the old behaviour:** only brickwork, slab and doors/windows, with no wastage. `test_full_boq_total`
must still give 74135.40.

**Measures, in metres.** Dimensions are taken as centre to centre of the outer walls.

- `Le`, `Li` = total length of external and internal walls. `L` = both.
- `t` = thickness of a wall, `H` = its height.
- `Inside` = max(0, slab area − Σ external length × t ÷ 2 − Σ internal length × t).
- `Openings` = Σ width × height × count.
- `Finish` = max(0, 2 × Σ(length × H) − 2 × Openings + Inside). This covers both faces of all walls, plus the ceiling.

| Module | Group | Measure | Materials |
|---|---|---|---|
| `brickwork` | Structure | Σ length × H × t − openings − (lintels, roof beams and columns inside the walls, if those modules run), m³ | brickwork |
| `slab` | Structure | area × thickness, m³ | RCC, 80 kg/m³ |
| `column` | Structure | count × width × depth × height, m³; plus a footing each, side² × thickness | RCC, 150 kg/m³; footing RCC, 80 kg/m³ |
| `foundation` | Structure | footing: (Le × external width + Li × internal width) × footing thickness, m³; wall: (Le × 0.400 + Li × 0.230) × (depth − footing thickness + plinth height − plinth beam depth), m³ | footing: lean concrete; wall: brickwork |
| `plinth_beam` | Structure | L × width × depth, m³ | RCC, 100 kg/m³ |
| `ground_floor` | Structure | filling: Inside × (plinth height − floor concrete); concrete: Inside × floor concrete, m³ | filling; lean concrete |
| `lintel` | Structure | Σ (opening width + 2 × bearing) × t of its wall × depth × count, m³ | RCC, 80 kg/m³ |
| `roof_beam` | Structure | L × width × depth, m³ | RCC, 120 kg/m³ |
| `doors_windows` | Doors and windows | counts | doors; windows |
| `plaster` | Finishes | Finish, m² | mortar, `plaster_mm` thick |
| `floor_tiles` | Finishes | Inside + max(0, Le + 2 × Li − 2 × Σ door widths) × skirting height, m² | tiles × (1 + tile wastage); mortar bedding under Inside |
| `wall_finish` | Finishes | Finish, m² | paint **or** whitewash, never both |
| `wiring` | Electrical | points = `electrical_points` if given, else rooms × points per room | wire = points × run × wires; conduit = points × run; fittings per point; 1 distribution board |

- *Brickwork*, *RCC* (1:1.5:3) and *mortar* (1:6) use the norms of `plan.md` Task 3. *Lean concrete* uses 1:4:8 with the
  concrete dry factor.
- What displaces brickwork: a lintel its full volume; a roof beam length × wall thickness × beam depth; a column its
  volume. Net brickwork is never below 0.
- No rooms read: use the number of internal wall segments + 1.
- **Wastage** of 5% goes on bricks, cement, sand, aggregate, steel and filling. Not on doors, windows, paint or wiring.
- Add up unrounded materials over all modules first, then apply wastage, then round **once** (plan.md, rule 8). Paint,
  whitewash, tiles, wire and conduit: 2 decimals. Filling: 3. Points and boards: whole numbers.
- `items` stays the list of materials and gives `total_cost`. New lines follow the old ones: Filling (m3), Floor tiles
  (m2), Putty and paint or Whitewash (m2), Electric wire (m), Conduit (m), Switches and boxes (points),
  Distribution board (nos).
- `works` has one row per module that ran, priced from its own unrounded materials with wastage. It differs from the
  total by a few hundred rupees because of rounding: show that as a "Rounding" row and don't hide it.

- [ ] **Write `tests/test_modules.py` first.** Defaults everywhere; D1 and WN1 sit in W1, D2 in W2; all modules except
  `column`.

**Small house:** W1 5000, 5000, 4000, 4000; W2 4000; D1 900×2100 ×1; D2 750×2100 ×1; WN1 1200×1200 ×2; S1 5000×4000;
2 rooms.

| What | Expected |
|---|---|
| Measures | Inside 17.47 m²; Finish 136.78 m²; brickwork 10.979 m³; footing 2.79 m³; foundation wall 8.12 m³; plinth beam 1.012 m³; filling 6.114 m³ (1.747 m³ concrete); lintels 0.163 m³; roof beam 1.518 m³; tiles 19.74 m² |
| Materials | bricks 10027; cement 100; sand 12.75; aggregate 9.095; steel 521.22; doors 2; windows 2; filling 6.42; tiles 21.32; paint 136.78; wire 288; conduit 96; points 12; boards 1 |
| **Total** | **248134.10** |

**The sample drawings,** from their truth files, with standard sizes (every door 900×2100):

| Drawing | Rooms | Today | All modules | With whitewash |
|---|---|---|---|---|
| `plan_v1` | 2 | 204231.40 | **451035.00** | 437803.02 |
| `plan_v2` | 3 | 266226.00 | **593384.20** | 575808.34 |
| `plan_v3` | 3 | 281556.30 | **623218.95** | 605017.69 |
| `plan_v4` | 2 | 183928.40 | **410820.90** | 398553.52 |

"Today" is `modules=None` with no `wall` on the openings. `plan_v1` + `plan_v2` + `plan_v3` twice = 2290857.10.

Materials of `plan_v3`, all modules: bricks 21574; cement 276; sand 33.071; aggregate 27.31; steel 1524.13; doors 4;
windows 4; filling 26.849; tiles 84.93; paint 343.42; wire 432; conduit 144; points 18; boards 1.

| Other tests | Expected |
|---|---|
| Add one WN1 to the small house | fewer bricks; one more window |
| Make a W1 1000 longer | more bricks; larger foundation and plaster measures |
| 4 columns 230×300×3000, module `column` | 0.828 m³ + footings 1.2 m³; steel 220.2 kg before wastage |
| No `wall` on an opening | deducted at the thickest wall, as before |
| `wall_finish: "none"` | no paint or whitewash line |
| `electrical_points: 25` | 25 points, whatever the number of rooms |

These numbers come from a separate reference calculation. If one doesn't match, look for the difference in the code
first; never adjust an assumption to reach a number.

- [ ] Implement. **Check:** the new and all existing tests pass.
- [ ] Commit: `feat: work modules`

## Task 17: Read what the modules need (`prompts.py`, `progress.py`)

One call, as before: Gemma returns a little more. Don't change existing wording, only add.

**Example JSON:** add `"floor_level": "ground"` after `"sheet_kind"`; `"wall": "W2"` to the D1 opening; and after
`"slabs"`: `"columns": [{"label": "C1", "count": 4, "confidence": 0.9}]`,
`"rooms": [{"name": "Bedroom", "confidence": 0.9}]`, `"electrical_points": null`.

**Step 0,** at the end:

```
Set "floor_level" to "upper" ONLY if the title or notes say it is a first, second, upper or typical
floor or a terrace. Set it to "ground" if they say ground floor. Otherwise "unknown".
```

**Step 1:** `"type"` may also be `"column"`: a small filled or hatched square, rectangle or circle, usually tagged C1, C2.

**Step 3,** at the end:

```
Give each entry the tag of the wall it sits in as "wall". If the same door or window tag sits in
walls with different tags, make one entry for each wall tag, each with its own count.
```

**After step 4:**

```
STEP 4B - COLUMNS, ROOMS, ELECTRICAL. Report only what is drawn.
  - "columns": one entry per column tag with its total count. Most small plans have NONE: then
    use []. A wall corner, a wall end or a thick wall is NOT a column.
  - "rooms": one entry for every enclosed room. Use the name written in it, or "" if there is none.
  - "electrical_points": the number of light, fan, switch and socket symbols if they are drawn.
    Otherwise null. Never guess.
```

- [ ] In `check_sheet`, add one problem: an opening whose `wall` is given but is not a wall tag. Missing rooms are not a
  problem: Task 16 has a fallback.
- [ ] `progress.py`: add `columns` and `rooms` to `SECTIONS`, between slabs and warnings.
- [ ] `feasibility_test.py` keeps passing: it already adds up several entries with the same tag. Add `rooms` (2, 3, 3, 2)
  and `columns` (0) to the truth files, and compare them.
- [ ] **Check:** tests pass. With a key, read `plan_v3.png` and `plan_v3_scan.jpg`: both must give 3 rooms, no columns, and
  D2 in W2.
- [ ] Commit: `feat: read rooms, columns and the wall of each opening`

## Task 18: Gemma chooses the work (`work.py`, `gemma_client.py`, `jobs.py`)

**Flow for one drawing:** read → check → re-look if needed → **choose work** → **verify the choice** → bill.

It is one short text-only call: it sends the checked reading, not the picture. Don't make one call per module: under
heavy traffic every extra call is another chance to be refused.

**`gemma_client.choose_work(reading, on_update, control) -> WorkPlan`,** where `WorkPlan` is
`modules: list[{name: str, use: bool, reason: str}]`. `name` is a plain string, so one invented name can't spoil the reply.

- `_generate` and `_ask` accept no image.
- Give up quickly: at most 60 s of answering (`PLAN_LIMIT_S`), no waiting when the servers are busy, and one wait after a
  429. A failure here must **never** put the drawing back in the queue or lose the reading.

**Add to `prompts.py`:**

````python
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
````

**`work.py`** (pure): `verify(reading, plan: WorkPlan | None) -> list[ModuleChoice]`, always all 13, in the order above.

1. Unknown names are ignored. A module Gemma did not mention gets its rule value.
2. **No data, no module** (always off): `brickwork`, `foundation`, `plinth_beam`, `plaster`, `wall_finish` without walls;
   `slab` without slabs; `ground_floor`, `roof_beam`, `floor_tiles` without walls and a slab; `lintel` and
   `doors_windows` without openings; `column` without columns; `wiring` without walls.
3. **Always on if there is data:** `brickwork`, `slab`, `doors_windows`, `column`, `lintel`.
4. `foundation`, `plinth_beam`, `ground_floor`: off if `floor_level` is `upper`; on if it is `ground`; if it is
   `unknown`, Gemma decides.
5. `roof_beam`, `plaster`, `floor_tiles`, `wall_finish`, `wiring`: Gemma decides.
6. **Rule values,** when there is no plan: everything on that rules 2 and 4 allow; `unknown` counts as ground.
7. Where a rule overrules Gemma, use `chosen_by="rule"` and a reason that says so.

**`jobs.py`:** after `agent.read_sheet`, choose and verify, and put the result in `Sheet.work`. Cache it by the hash of the
reading. Add one line to the steps, for example `Plan: Gemma chose 12 of 13 modules. Left out: column (no columns were
read).` If Gemma failed: `Plan: Gemma had no time, so the standard rules chose 12 modules.` Never present a rule's choice
as Gemma's.

`Tracker` gets the step `"planning"`: "Choosing the work", 97%.

- [ ] **Tests:** `test_work.py` for every rule above; an upper floor has no foundation; an invented column is dropped; a
  failed call gives the rule values and the drawing still ends as `done`. The API test fixture must replace
  `gemma_client.choose_work`, so that no test ever reaches the real API.
- [ ] **Check with a key:** `plan_v3.png` and `plan_v3_scan.jpg` must get the **same** modules.
- [ ] Commit: `feat: Gemma chooses the work modules`

## Task 19: The page

- **One bill per drawing.** For each calculated drawing, call `/quantities` with only its rows, its modules, the rates and
  the assumed sizes. The combined bill adds up those bills line by line, so its total is exactly the sum. A schedule or
  elevation without rows gets no bill. Existing store tests about one merged payload may be adapted to this.
- **Combined bill:** above it, a small table with the cost of each drawing. If some drawings are waiting or failed, say
  "3 of 4 drawings calculated" next to the total.
- **"What this estimate includes":** a list in the drawing's review step, with a switch per module, Gemma's reason, and who
  chose it. The user's switch wins and re-prices at once.
- **A mark on every module,** in words: **Seen** (brickwork, slab, doors and windows, column), **Implied** (foundation,
  plinth beam, ground floor, lintel, roof beam) or **Assumed** (plaster, tiles, wall finish, wiring).
- **Bill:** two views, *By work* (default; groups with subtotals, plus the Rounding row) and *By material* (today's table).
- **Assumed sizes:** a collapsed panel under the rates, with a dropdown for the wall finish. Note: "These sizes are not on
  the drawings. Ask your engineer."
- **Openings table:** add the wall tag. **Columns** and **rooms:** editable rows like the others.
- Rename **Total cost** to **Materials cost**, with "Materials only. Excludes labour, plumbing, lamps and fans."
- Replace the hint about the thickest wall. Add names for all new rates, norms and breakdown keys.

- [ ] **Tests:** the combined total equals the sum of the drawings; switching a module off leaves it out of the payload;
  a user's switch survives when another drawing arrives.
- [ ] **Check:** `npm test`, `npm run build`, then the four images in a browser, at desktop width and at 390 px.
- [ ] Commit: `feat: bill by work, module switches, assumed sizes`

## Task 20: Tags belong to their file

Today all drawings share one set of tags. If W1 is 230 mm in one building and 115 mm in another, the first one silently
wins for both. Drawings are independent, so that is wrong.

- [ ] Merge tags per **file**, not per job, so a schedule page still completes the plan in the same PDF. `Project` gets
  `file_labels: dict[str, Labels]`; the page uses the tags of the drawing's own file, and keeps edits by file and tag.
- [ ] **Test:** two files with different W1 thicknesses keep their own; a PDF's schedule page still fills door sizes.
- [ ] **No time?** Then at least add a warning when two files give the same tag different sizes.
- [ ] Commit: `fix: tags are no longer shared between files`

## Task 21: Docs and last checks

- [ ] README: the modules, who decides what, the assumed sizes, materials only. Screenshot of the module list.
- [ ] `plan.md`: only a line at the top that points to this file.
- [ ] Re-run `feasibility_test.py` with the model the app really uses. `FEASIBILITY.md` was measured with
  `gemma-4-31b-it`, but the app's default is `gemma-4-26b-a4b-it`.
- [ ] All tests, both builds, the Docker image, and `git grep -in "gemini-" -- backend frontend/src` with no output.
- [ ] Commit: `docs: work modules`

---

## 4. The update is done when

1. The four images give four different, separately shown bills (the clean and the scanned 3-room plan may match), and the
   combined total is their sum.
2. With standard sizes and a perfect reading, those bills match the table in Task 16.
3. The clean and the scanned 3-room plan differ by less than 2%.
4. No module, tag or column appears that has no basis in the drawing or in the rules.
5. With Gemma's planning call blocked, every drawing still gets a bill.

## 5. Questions for the engineer (a person must ask)

Until these are answered, the defaults are guesses. Change `assumptions.json`, never the formulas.

1. Foundation width and depth for outer and inner walls, and the plinth height?
2. Load-bearing brick walls, or a concrete frame with columns?
3. Are beams under the slab on **all** walls right for houses of this size?
4. Does the ₹6-6.5 lakh include tiles, plaster and paint? Does the wiring include switches, boxes and the board?
5. Would the small 9 × 6 m plan also cost ₹6 lakh? This update gives about ₹4.5 lakh.
6. Local prices for tiles, paint, wire, filling, doors and windows (supply only)?

## 6. Not in this update

Plumbing, bathroom wall tiles, waterproofing, stairs, parapet, sunshades, excavation (labour only), wall materials other
than brick, footing design, and any structural check. The estimate is for budgeting, not for construction.
