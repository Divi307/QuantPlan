import io
import json
import threading
import time

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from google.genai import errors
from PIL import Image

from app import agent, gemma_client
from app.config import DEFAULTS_DIR
from app.main import app
from app.schemas import ExtractionResult, ReviewResult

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


@pytest.fixture(autouse=True)
def fake_gemma(monkeypatch):
    agent._cache.clear()

    def extract(image, use_cache=True, on_update=None):
        if image == b"busy":
            raise errors.ServerError(503, {"error": {"message": "busy", "status": "UNAVAILABLE"}})
        return EXAMPLE

    def review(image, previous, problems, on_update=None):
        return ReviewResult(decision="kept", notes=["The building is not a rectangle."], reading=previous)

    monkeypatch.setattr(gemma_client, "check_key", lambda: None)
    monkeypatch.setattr(gemma_client, "extract", extract)
    monkeypatch.setattr(gemma_client, "review", review)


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
    assert [s["name"] for s in project["sheets"]] == ["set.pdf p1", "set.pdf p2"]


def test_one_failed_sheet_does_not_lose_the_others():
    job = read(("good.png", b"one"), ("bad.png", b"busy"))
    assert job["status"] == "done"
    good, bad = job["project"]["sheets"]
    assert good["ok"] is True
    assert bad["ok"] is False
    assert "503" in bad["error"]
    assert len(job["project"]["extraction"]["walls"]) == 3
    alone = read(("bad.png", b"busy"))
    assert alone["status"] == "failed"
    assert "503" in alone["error"]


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
    assert [s.split(":")[0] for s in sheet["steps"]] == ["Read", "Check", "Re-look"]
    sheet = read(("plan.png", b"one"), review="false")["project"]["sheets"][0]
    assert sheet["steps"][-1].startswith("Re-look: turned off")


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
    assert [s["name"] for s in project["sheets"]] == ["photo.jpg", "photo.jpg (2)"]
    assert {w["sheet"] for w in project["extraction"]["walls"]} == {"photo.jpg", "photo.jpg (2)"}


def test_preview_image_is_served():
    sheets = read(("big.png", png_bytes(3200, 1000)), ("odd.png", b"one"))["project"]["sheets"]
    r = client.get(f"/images/{sheets[0]['image']}")
    assert r.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(r.content)).size == (1600, 500)
    assert sheets[1]["image"] == ""  # not an image: no preview
    assert client.get("/images/unknown").status_code == 404


def test_unknown_job_is_404():
    assert client.get("/jobs/unknown").status_code == 404


def test_progress_is_reported_per_sheet(monkeypatch):
    release = threading.Event()

    def extract(image, use_cache=True, on_update=None):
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
    assert job["project"] is None
    release.set()
    assert finish(job_id)["status"] == "done"


def test_live_updates_reach_the_job(monkeypatch):
    release = threading.Event()

    def extract(image, use_cache=True, on_update=None):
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
