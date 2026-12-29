import io
import json
import threading
import time

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from google.genai import errors
from PIL import Image

from app import agent, gemma_client, jobs
from app.config import DEFAULTS_DIR
from app.main import app
from app.modules import ALL_MODULES
from app.schemas import ExtractionResult, ReviewResult, WorkPlan

client = TestClient(app)
RATES = json.loads((DEFAULTS_DIR / "rates.json").read_text())

# The full example of test_calc.py, with no sizes written on the drawing.
EXAMPLE = ExtractionResult(
    summary="Test plan.",
    labels={
        "W1": {"type": "wall", "wall_kind": "external"},
        "W2": {"type": "wall", "wall_kind": "internal"},
        "D1": {"type": "door"},
        "WN1": {"type": "window"},
        "S1": {"type": "slab"},
    },
    walls=[{"label": "W1", "length_mm": 5000}, {"label": "W1", "length_mm": 4000},
           {"label": "W2", "length_mm": 3000}],
    openings=[{"label": "D1", "count": 2}, {"label": "WN1", "count": 1}],
    slabs=[{"label": "S1", "length_mm": 5000, "width_mm": 4000}],
)

PLAN = WorkPlan(modules=[{"name": m, "use": m != "column", "reason": "It is a house."} for m in ALL_MODULES])


@pytest.fixture(autouse=True)
def fake_gemma(monkeypatch):
    agent._cache.clear()

    def extract(image, use_cache=True, on_update=None, control=None):
        if image == b"bad":
            raise ValueError("This is not a drawing.")
        return EXAMPLE

    def review(image, previous, problems, on_update=None, control=None):
        return ReviewResult(decision="kept", notes=["The building is not a rectangle."], reading=previous)

    monkeypatch.setattr(gemma_client, "check_key", lambda: None)
    monkeypatch.setattr(gemma_client, "extract", extract)
    monkeypatch.setattr(gemma_client, "review", review)
    monkeypatch.setattr(gemma_client, "choose_work", lambda reading, on_update=None, control=None: PLAN)


def start(*files, **form):
    return client.post("/read", files=[("files", f) for f in files], data=form)


def finish(job_id):
    """Poll the job until it ends, as the page does."""
    for _ in range(200):
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("the job never finished")


def read(*files, **form):
    r = start(*files, **form)
    assert r.status_code == 202, r.text
    return finish(r.json()["job_id"])


def pdf_bytes(*sizes):
    pdf = pdfium.PdfDocument.new()
    for size in sizes:
        pdf.new_page(*size)
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def png_bytes(width, height):
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "PNG")
    return out.getvalue()


def price(project, rates=RATES):
    return client.post("/quantities", json={
        "extraction": project["extraction"], "labels": project["labels"], "rates": rates})


def test_health():
    body = client.get("/health").json()
    assert body["ok"] is True
    assert body["model"].startswith("gemma-")


def test_one_image_then_rates_gives_hand_checked_total():
    project = read(("plan.png", b"one"))["project"]
    assert project["labels"]["W2"]["thickness_mm"] == 115
    assert "thickness_mm" in project["labels"]["W2"]["assumed"]
    assert price(project).json()["total_cost"] == 74135.40


def test_two_sheets_are_added_together():
    project = read(("a.png", b"one"), ("b.png", b"two"))["project"]
    walls = project["extraction"]["walls"]
    assert len(walls) == 6
    assert {w["sheet"] for w in walls} == {"a.png", "b.png"}
    doors = next(i for i in price(project).json()["items"] if i["item"] == "Doors")
    assert doors["qty"] == 4


def test_pdf_pages_become_sheets():
    project = read(("set.pdf", pdf_bytes((595, 842), (842, 595))))["project"]
    assert sorted(s["name"] for s in project["sheets"]) == ["set.pdf p1", "set.pdf p2"]


def test_one_failed_sheet_does_not_lose_the_others():
    job = read(("good.png", b"one"), ("bad.png", b"bad"))
    assert job["status"] == "done"
    good, bad = job["sheets"]
    assert (good["state"], bad["state"]) == ("done", "failed")
    assert bad["error"] == "This is not a drawing."
    assert [s["name"] for s in job["project"]["sheets"]] == ["good.png"]
    assert len(job["project"]["extraction"]["walls"]) == 3
    alone = read(("bad.png", b"bad"))
    assert alone["status"] == "done"
    assert alone["project"] is None


def test_quantities_after_user_edit():
    project = read(("plan.png", b"one"))["project"]
    project["labels"]["W1"]["height_mm"] = 0
    assert price(project).json()["total_cost"] < 74135.40


def test_norms_are_not_user_input():
    project = read(("plan.png", b"one"))["project"]
    assert price(project, {**RATES, "norms": {"bricks_per_m3": 1}}).status_code == 422
    assert price(project, {}).status_code == 422
    assert client.get("/defaults").json()["norms"]["bricks_per_m3"] == 500


def test_each_sheet_has_summary_and_agent_log():
    sheet = read(("plan.png", b"one"))["project"]["sheets"][0]
    assert sheet["kind"] == "floor_plan"
    assert sheet["summary"] == "Test plan."
    assert [s.split(":")[0] for s in sheet["steps"]] == ["Read", "Check", "Re-look", "Plan"]
    sheet = read(("plan.png", b"one"), review="false")["project"]["sheets"][0]
    assert sheet["steps"][-2].startswith("Re-look: turned off")


def test_missing_key_fails_at_once(monkeypatch):
    def no_key():
        raise gemma_client.MissingKeyError("GEMINI_API_KEY is not set.")

    monkeypatch.setattr(gemma_client, "check_key", no_key)
    r = start(("plan.png", b"one"))
    assert r.status_code == 500
    assert "GEMINI_API_KEY" in r.json()["detail"]


def test_damaged_pdf_is_named():
    r = start(("good.png", b"one"), ("broken.pdf", b"%PDF-1.7 not really"))
    assert r.status_code == 400
    assert "broken.pdf" in r.json()["detail"]


def test_same_named_files_stay_apart():
    project = read(("photo.jpg", b"one"), ("photo.jpg", b"two"))["project"]
    assert sorted(s["name"] for s in project["sheets"]) == ["photo.jpg", "photo.jpg (2)"]
    assert {w["sheet"] for w in project["extraction"]["walls"]} == {"photo.jpg", "photo.jpg (2)"}


def test_preview_image_is_served():
    sheets = read(("big.png", png_bytes(3200, 1000)), ("odd.png", b"one"))["project"]["sheets"]
    images = {s["name"]: s["image"] for s in sheets}
    r = client.get(f"/images/{images['big.png']}")
    assert r.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(r.content)).size == (1600, 500)
    assert images["odd.png"] == ""  # not an image: no preview
    assert client.get("/images/unknown").status_code == 404


def test_unknown_job_is_404():
    assert client.get("/jobs/unknown").status_code == 404


def test_progress_is_reported_per_sheet(monkeypatch):
    release = threading.Event()

    def extract(image, use_cache=True, on_update=None, control=None):
        if image == b"slow":
            release.wait(5)
        return EXAMPLE

    monkeypatch.setattr(gemma_client, "extract", extract)
    job_id = start(("fast.png", b"one"), ("slow.png", b"slow")).json()["job_id"]
    states = {}
    for _ in range(200):
        job = client.get(f"/jobs/{job_id}").json()
        states = {s["name"]: s["state"] for s in job["sheets"]}
        if states["fast.png"] == "done":
            break
        time.sleep(0.02)
    assert states == {"fast.png": "done", "slow.png": "reading"}
    assert job["status"] == "running"
    assert [s["name"] for s in job["project"]["sheets"]] == ["fast.png"]  # usable before the rest is read
    release.set()
    assert finish(job_id)["status"] == "done"


def test_live_updates_reach_the_job(monkeypatch):
    release = threading.Event()

    def extract(image, use_cache=True, on_update=None, control=None):
        on_update("writing", '{"labels": {"W1": {"type": "wall"}}, "walls": [{"label": "W1", "length_mm": 9000,')
        release.wait(5)
        return EXAMPLE

    monkeypatch.setattr(gemma_client, "extract", extract)
    job_id = start(("plan.png", b"one")).json()["job_id"]
    for _ in range(200):
        sheet = client.get(f"/jobs/{job_id}").json()["sheets"][0]
        if sheet["found"]["walls"]:
            break
        time.sleep(0.02)
    assert sheet["activity"] == "Reading walls: W1, 9000 mm"
    assert sheet["found"] == {"tags": 1, "walls": 1, "openings": 0, "slabs": 0}
    assert 0 < sheet["percent"] < 100
    release.set()
    sheet = finish(job_id)["sheets"][0]
    assert sheet["percent"] == 100
    assert sheet["found"] == {"tags": 5, "walls": 3, "openings": 3, "slabs": 1}  # openings: doors and windows


def wait_for(job_id, check):
    for _ in range(300):
        job = client.get(f"/jobs/{job_id}").json()
        if check(job):
            return job
        time.sleep(0.02)
    raise AssertionError(f"never happened: {job}")


BUSY = errors.ServerError(503, {"error": {"message": "busy", "status": "UNAVAILABLE"}})


def test_busy_drawing_goes_back_to_the_queue_until_it_is_read(monkeypatch):
    tries = []

    def extract(image, use_cache=True, on_update=None, control=None):
        tries.append(image)
        if len(tries) < 5:
            raise BUSY
        return EXAMPLE

    monkeypatch.setattr(gemma_client, "extract", extract)
    job = read(("plan.png", b"one"))
    assert job["sheets"][0]["state"] == "done"
    assert len(tries) == 5


def test_daily_limit_is_not_tried_again(monkeypatch):
    def extract(image, use_cache=True, on_update=None, control=None):
        raise errors.ClientError(429, {"error": {"details": [{"quotaId": "RequestsPerDay"}]}})

    monkeypatch.setattr(gemma_client, "extract", extract)
    sheet = read(("plan.png", b"one"))["sheets"][0]
    assert sheet["state"] == "failed"
    assert "daily limit" in sheet["error"]


def test_unreadable_replies_stop_after_a_few_rounds(monkeypatch):
    tries = []

    def extract(image, use_cache=True, on_update=None, control=None):
        tries.append(1)
        raise gemma_client.BadReply("not JSON")

    monkeypatch.setattr(gemma_client, "extract", extract)
    assert read(("plan.png", b"one"))["sheets"][0]["state"] == "failed"
    assert len(tries) == 3


def test_removing_a_drawing_stops_its_reading(monkeypatch):
    stopped = threading.Event()

    def extract(image, use_cache=True, on_update=None, control=None):
        if image == b"slow":
            try:
                control.sleep(5)
            except gemma_client.Removed:
                stopped.set()
                raise
        return EXAMPLE

    monkeypatch.setattr(gemma_client, "extract", extract)
    job_id = start(("fast.png", b"one"), ("slow.png", b"slow")).json()["job_id"]
    job = wait_for(job_id, lambda j: j["sheets"][0]["state"] == "done" and j["sheets"][1]["state"] == "reading")
    left = client.delete(f"/jobs/{job_id}/sheets/{job['sheets'][1]['id']}").json()
    assert stopped.wait(1)
    assert [s["name"] for s in left["sheets"]] == ["fast.png"]
    assert left["status"] == "done"
    assert client.delete(f"/jobs/{job_id}/sheets/unknown").status_code == 404


def test_removing_a_read_drawing_takes_it_out_of_the_project():
    job_id = start(("a.png", b"one"), ("b.png", b"two")).json()["job_id"]
    job = finish(job_id)
    left = client.delete(f"/jobs/{job_id}/sheets/{job['sheets'][0]['id']}").json()
    assert {w["sheet"] for w in left["project"]["extraction"]["walls"]} == {"b.png"}
    left = client.delete(f"/jobs/{job_id}/sheets/{job['sheets'][1]['id']}").json()
    assert left["project"] is None


def test_removed_drawing_never_starts(monkeypatch):
    release, seen = threading.Event(), []

    def extract(image, use_cache=True, on_update=None, control=None):
        seen.append(image)
        release.wait(5)
        return EXAMPLE

    monkeypatch.setattr(gemma_client, "extract", extract)
    job_id = start(*((f"{i}.png", str(i).encode()) for i in range(4))).json()["job_id"]
    job = wait_for(job_id, lambda j: [s["state"] for s in j["sheets"]].count("reading") == 3)
    assert job["sheets"][3]["state"] == "waiting"
    client.delete(f"/jobs/{job_id}/sheets/{job['sheets'][3]['id']}")
    release.set()
    finish(job_id)
    assert b"3" not in seen


def test_drawings_can_be_added_to_a_running_queue():
    job_id = start(("photo.jpg", b"one")).json()["job_id"]
    finish(job_id)
    assert start(("photo.jpg", b"two"), job_id=job_id).json()["job_id"] == job_id
    job = finish(job_id)
    assert [s["name"] for s in job["sheets"]] == ["photo.jpg", "photo.jpg (2)"]
    assert len(job["project"]["extraction"]["walls"]) == 6
    assert start(("a.png", b"one"), job_id="unknown").status_code == 404


def test_queue_stops_when_the_page_is_closed(monkeypatch):
    def extract(image, use_cache=True, on_update=None, control=None):
        raise BUSY

    monkeypatch.setattr(gemma_client, "extract", extract)
    monkeypatch.setattr(jobs, "PAGE_GONE_S", 0.2)
    job_id = start(("plan.png", b"one")).json()["job_id"]
    time.sleep(0.6)
    assert client.get(f"/jobs/{job_id}").json()["sheets"][0]["state"] == "failed"


FOUR_PAGES = pdf_bytes(*[(595, 842)] * 4)


def test_pdf_page_count():
    assert client.post("/pdf", files={"file": ("set.pdf", FOUR_PAGES)}).json() == {"pages": 4}
    r = client.post("/pdf", files={"file": ("broken.pdf", b"%PDF-1.7 not really")})
    assert r.status_code == 400
    assert "broken.pdf" in r.json()["detail"]
    assert client.post("/pdf", files={"file": ("a.pdf", b"not a pdf")}).status_code == 400


def test_only_the_chosen_pages_are_read():
    job = read(("set.pdf", FOUR_PAGES), ("a.png", b"one"), pages="[[2, 4], []]")
    assert [(s["name"], s["file"], s["page"], s["pages"]) for s in job["sheets"]] == [
        ("set.pdf p2", "set.pdf", 2, 4), ("set.pdf p4", "set.pdf", 4, 4), ("a.png", "a.png", None, None)]
    assert {s["file"] for s in job["project"]["sheets"]} == {"set.pdf", "a.png"}


@pytest.mark.parametrize("pages", ["[[5]]", "[[0]]", "[[1], [2]]", "nonsense"])
def test_pages_that_do_not_exist_are_refused(pages):
    r = start(("set.pdf", FOUR_PAGES), pages=pages)
    assert r.status_code == 400
    assert "page" in r.json()["detail"]


def test_same_pdf_added_later_is_a_file_of_its_own():
    job_id = start(("set.pdf", FOUR_PAGES), pages="[[1]]").json()["job_id"]
    start(("set.pdf", FOUR_PAGES), pages="[[1, 2]]", job_id=job_id)
    assert [s["name"] for s in finish(job_id)["sheets"]] == ["set.pdf p1", "set.pdf (2) p1", "set.pdf (2) p2"]


def test_long_pdf_needs_a_choice_of_pages():
    long = pdf_bytes(*[(100, 100)] * 31)
    assert start(("long.pdf", long)).status_code == 413
    assert start(("long.pdf", long), pages="[[31]]").status_code == 202


def test_every_drawing_gets_its_work():
    sheet = read(("plan.png", b"one"))["project"]["sheets"][0]
    assert [w["name"] for w in sheet["work"]] == list(ALL_MODULES)
    assert {w["name"] for w in sheet["work"] if not w["use"]} == {"column"}
    assert sheet["steps"][-1].startswith("Plan: Gemma chose 12 of 13 modules.")
    assert sheet["floor_level"] == "unknown"


@pytest.mark.parametrize("error", [BUSY, gemma_client.BadReply("not JSON"), gemma_client.TookTooLong(), RuntimeError("odd")])
def test_failed_planning_never_loses_the_reading(monkeypatch, error):
    calls = []

    def choose_work(reading, on_update=None, control=None):
        calls.append(1)
        raise error

    monkeypatch.setattr(gemma_client, "choose_work", choose_work)
    job = read(("plan.png", b"one"))
    sheet = job["project"]["sheets"][0]
    assert job["sheets"][0]["state"] == "done"
    assert len(calls) == 1
    assert sum(w["use"] for w in sheet["work"]) == 12
    assert {w["chosen_by"] for w in sheet["work"]} == {"rule"}
    assert "Gemma had no time" in sheet["steps"][-1]


def test_schedule_needs_no_planning(monkeypatch):
    def extract(image, use_cache=True, on_update=None, control=None):
        return ExtractionResult(sheet_kind="schedule", labels={"D1": {"type": "door", "width_mm": 800}})

    def choose_work(reading, on_update=None, control=None):
        raise AssertionError("not needed")

    monkeypatch.setattr(gemma_client, "extract", extract)
    monkeypatch.setattr(gemma_client, "choose_work", choose_work)
    sheet = read(("schedule.png", b"one"))["project"]["sheets"][0]
    assert not any(w["use"] for w in sheet["work"])


def test_quantities_with_modules_and_assumed_sizes():
    project = read(("plan.png", b"one"))["project"]
    defaults = client.get("/defaults").json()
    body = {"extraction": project["extraction"], "labels": project["labels"], "rates": RATES,
            "modules": ["plaster", "wall_finish"], "assumptions": {**defaults["assumptions"], "wall_finish": "whitewash"}}
    boq = client.post("/quantities", json=body).json()
    assert [w["module"] for w in boq["works"]] == ["plaster", "wall_finish"]
    assert "Whitewash" in [i["item"] for i in boq["items"]]
    for wrong in ({"modules": ["pool"]}, {"assumptions": {**defaults["assumptions"], "plaster_mm": -1}},
                  {"rates": {**RATES, "brick_per_nos": -8}}):
        assert client.post("/quantities", json=body | wrong).status_code == 422


def test_tags_belong_to_their_file(monkeypatch):
    def plan(thickness):
        labels = {"W1": {"type": "wall", "wall_kind": "external", "thickness_mm": thickness}, "D1": {"type": "door"}}
        return EXAMPLE.model_copy(update={"labels": ExtractionResult(labels=labels).labels})

    pages = iter([plan(230), ExtractionResult(sheet_kind="schedule", labels={"D1": {"type": "door", "width_mm": 750}})])

    def extract(image, use_cache=True, on_update=None, control=None):
        return plan(115) if image == b"one" else next(pages)

    monkeypatch.setattr(gemma_client, "extract", extract)
    job_id = start(("a.png", b"one")).json()["job_id"]
    finish(job_id)
    different_pages = pdf_bytes((595, 842), (842, 595))
    assert start(("set.pdf", different_pages), job_id=job_id).status_code == 202
    project = finish(job_id)["project"]
    tags = project["file_labels"]
    assert (tags["a.png"]["W1"]["thickness_mm"], tags["set.pdf"]["W1"]["thickness_mm"]) == (115, 230)
    assert (tags["a.png"]["D1"]["width_mm"], tags["set.pdf"]["D1"]["width_mm"]) == (900, 750)
