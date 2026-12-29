# QuantPlan

QuantPlan is a Gemma 4 powered quantity and cost analysis tool for civil engineers. Upload a building's
drawings (images or PDFs) or photograph one: Gemma 4 reads them and chooses the work each one needs, and Python turns
that into a Bill of Quantities with the cost of the materials in rupees.

1. **Drawings.** Drop in the sheets and press **Read drawings**. They wait in a queue, and each one gets its own tab
   as soon as Gemma has read it. A checker looks for missed walls and misread numbers, and Gemma looks again once if
   something seems wrong. For a PDF with several pages, choose all pages or only some, such as `1-3, 5`. You can add or
   remove drawings at any time, also while they are being read. Once every drawing is read, choosing files again asks
   whether to add them to this calculation or start a new one.
2. **Check.** Compare each plan with what was read, and correct, add or delete anything. The left and right arrows go
   from plan to plan. **What this estimate includes** lists the kinds of work, with Gemma's reason for each. Switch any
   of them on or off. One button confirms all plans.
3. **Rates and cost.** Enter your local prices once, for all drawings, and press **Calculate total BOQ**. See the total,
   or pick a file, and for a PDF a page, under **Bill for**. Type over a rate under **By material** in any bill, and
   every bill follows. Drawings that are read later wait outside the total: **Update total BOQ** shows them first, and
   **Accept and update total** adds them. Messages under the header say what was read and what changed.

When Gemma's servers are busy, a drawing goes back to the queue until it is read. When Gemma works on one drawing for
more than 5 minutes, it is stopped and marked as "Could not be read".

**Gemma only.** The only AI model used is Gemma 4, through the Gemini API: `gemma-4-26b-a4b-it` by default, with
`gemma-4-31b-it` as the slower alternative. The app refuses to start with any other kind of model. Gemma reads
and chooses the work; Python does every calculation.

**Materials only.** The cost has no labour, contractor's profit or added GST, and no plumbing, lamps or fans. It is for
budgeting, not for construction.

## Who decides what

Every kind of work is a module of its own in Python:

| Mark on the page | Modules |
|---|---|
| **Seen** on the drawing | brickwork, slab, doors and windows, columns |
| **Implied** by what was seen | foundation, plinth beam, ground floor, lintels, roof beams |
| **Assumed** in a finished building | plaster, floor tiles, paint or whitewash, wiring |

![The list of work in an estimate, with Gemma's reasons](docs/work-modules.png)

1. **Gemma chooses.** After reading a drawing, Gemma gets the checked reading once more, as text, and says for every
   module whether this drawing needs it and why. A garage may do without tiles, and an upper floor has no foundation.
2. **Rules check the choice.** Nothing is priced that has no basis in the drawing: no columns read, no columns in the
   bill. What was read is always priced. An upper floor never gets a foundation.
3. **You have the last word,** with the switches. The page says for every module who chose it.

If Gemma's servers are too busy to choose, the rules do it alone, and the page says so. The reading is never lost.

Sizes that no floor plan shows, such as the foundation depth, are **assumed sizes**. They are listed under the rates and
can be changed. Ask an engineer to confirm them before relying on a result.

## Run it with Docker

You need Docker and a Gemini API key. Copy `backend/.env.example` to `backend/.env` and put your key in it, without
quotes or spaces around `=`. Then, in the main folder:

```
docker build -t quantplan .
docker run --rm -p 8000:8000 --env-file backend/.env quantplan
```

Open http://localhost:8000.

## Run it for development

You need Python 3.11 or newer (3.13 recommended) and Node 24. The commands are for Windows PowerShell; on macOS or
Linux use `.venv/bin/python` in place of `.venv\Scripts\python`.

Backend, in `backend` (with the key in `backend/.env`):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Frontend, in a second terminal in `frontend`:

```powershell
npm install
npm start
```

Open http://localhost:4200. The API can be tried at http://127.0.0.1:8000/docs.

| Route | What it does |
|---|---|
| `GET /health` | Shows that the backend is running, and the model it uses |
| `GET /defaults` | Starting prices, building norms, standard and assumed sizes |
| `POST /pdf` | Number of pages in a PDF |
| `POST /read` | Puts drawings in the queue, of a new job or of the given `job_id`, and returns the job id. `pages` chooses the pages of each PDF |
| `GET /jobs/{id}` | Progress of every drawing, and the ones read so far |
| `DELETE /jobs/{id}/sheets/{sheet_id}` | Takes a drawing out, and stops Gemma if it is being read |
| `GET /images/{id}` | Preview of one sheet |
| `POST /quantities` | Calculates the bill of one drawing from its `modules` and `assumptions`; never calls Gemma |

### Settings

| Environment variable | Meaning |
|---|---|
| `GEMINI_API_KEY` | Your key (required) |
| `GEMMA_MODEL_OVERRIDE` | Another Gemma model, such as `gemma-4-31b-it` |
| `ENABLE_THINKING` | `true` lets Gemma think before answering, which can be slower |

## Tests

```powershell
cd backend; .venv\Scripts\python -m pytest -q
cd frontend; npm test
```

The tests never call the real API. To measure how well Gemma reads the sample drawings (this makes real calls), run
this in `backend`. The result is written to `FEASIBILITY.md`.

```powershell
.venv\Scripts\python scripts\feasibility_test.py --parallel 2
```

## What each file does

| File | Purpose |
|---|---|
| `backend/app/config.py` | Model name, key, paths and limits |
| `backend/app/schemas.py` | All JSON shapes |
| `backend/app/modules.py` | The work modules: from sizes to materials |
| `backend/app/work.py` | The rules that check Gemma's choice of work |
| `backend/app/calc.py` | Adds up the modules, rounds and prices them |
| `backend/app/labels.py` | Merges sheets and fills in standard sizes |
| `backend/app/prompts.py` | The three Gemma prompts |
| `backend/app/gemma_client.py` | Every Gemma call: image preparation, retries, JSON parsing, cache, logs |
| `backend/app/agent.py` | Read, check, re-look, verify |
| `backend/app/progress.py` | Turns Gemma's streamed reply into live progress |
| `backend/app/sheets.py` | Splits uploads into sheets, checks limits, keeps previews |
| `backend/app/jobs.py` | The queue: reads sheets in the background, three at a time |
| `backend/app/main.py` | The routes; also serves the built page |
| `backend/app/defaults/` | Starting prices, fixed norms, standard sizes, assumed sizes |
| `backend/scripts/` | Sample drawings and the accuracy test |
| `frontend/src/app/store.ts` | All state of the page |
| `frontend/src/app/pages.ts` | Checks the page numbers people type |
| `frontend/src/app/again` | Asks whether to add drawings or start a new calculation |
| `frontend/src/app/bills.ts` | Adds the bills of several drawings |
| `frontend/src/app/work` | The list of work, with a switch for each module |
| `frontend/src/app/upload`, `progress`, `sheets-nav`, `review`, `readings`, `rates`, `cost` | The parts of the page |
| `frontend/src/styles.scss` | Colours, font and Material theme |
| `Dockerfile` | Builds the page and the backend into one image |

## How the cost is calculated

- **Brickwork:** length × height × thickness of every wall, minus doors and windows, and minus the lintels,
  beams and columns inside the walls. Openings are deducted at the thickness of the wall they sit in; if that is unknown,
  at the thickest wall of the drawing.
- **Bricks:** 500 per m³ of brickwork.
- **Mortar:** 0.25 m³ per m³ of brickwork, × 1.33 for dry volume, mixed 1:6 (cement : sand).
- **Slab concrete:** area × thickness, × 1.54 for dry volume, mixed 1:1.5:3 (cement : sand : aggregate).
- **Steel:** 80 kg per m³ of slab, lintel and column footing, 100 of plinth beam, 120 of roof beam, 150 of column.
- **Foundation and ground floor:** lean concrete 1:4:8 under the walls and the floor, brickwork up to the plinth, filling.
- **Plaster and paint:** both faces of all walls without the openings, and the ceiling.
- **Wiring:** the symbols on the drawing, or 6 points for every room.
- **Wastage:** 5% on bricks, cement, sand, aggregate, steel and filling, and 8% on tiles.
- **Cement:** mortar and concrete together, 0.0347 m³ per bag, rounded up to whole bags once per drawing.

Every drawing has its own bill, and the combined total is their sum. The same drawing uploaded twice counts twice. The
full formulas are in [update.md](update.md), Task 16.

Sizes that are not written on the drawing are filled with standard sizes and marked "Standard". The
starting prices are placeholders. Check the norms against the IS codes before relying on a result.

## Deploy on Azure Container Apps

With Docker running and the Azure CLI signed in (`az login`), run this in the main folder:

```
powershell -ExecutionPolicy Bypass -File deploy\azure.ps1
```

Add `-DryRun` to only see the steps. Run it again to publish a new version at the same address.
[deploy/README.md](deploy/README.md) explains the preparation, updates, logs, costs and how to delete everything. The
app always runs as exactly one replica, because reading jobs are kept in memory. Afterwards, open it on a phone and test
**Take a photo**.

There is no login: anyone with the address can use the app and your API quota. Every restart empties the cache, so
read the demo drawings once before a demo.
