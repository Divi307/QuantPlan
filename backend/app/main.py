"""The HTTP routes: read drawings, then calculate quantities and cost. Also serves the built page."""
import json

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import config, gemma_client, jobs, sheets
from app.calc import NORMS, compute_boq
from app.labels import load_standard_sizes
from app.schemas import Boq, JobStarted, QuantitiesRequest, Rates, ReadJob

app = FastAPI(title="QuantPlan")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


def load_default_rates() -> Rates:
    return Rates(**json.loads((config.DEFAULTS_DIR / "rates.json").read_text(encoding="utf-8")))


@app.get("/health")
def health() -> dict:
    return {"ok": True, "model": config.GEMMA_MODEL}


@app.get("/defaults")
def defaults() -> dict:
    return {"rates": load_default_rates(), "norms": NORMS, "standard_sizes": load_standard_sizes()}


@app.post("/read", status_code=202)
def read(files: list[UploadFile] = File(...), review: bool = Form(True)) -> JobStarted:
    """Start reading the drawings with Gemma. Ask GET /jobs/{job_id} for the progress and result."""
    limit = sheets.MAX_FILE_MB * 1024 * 1024 + 1  # one byte more shows that a file is too large
    try:
        gemma_client.check_key()
        images = sheets.split([(f.filename or "drawing", f.file.read(limit)) for f in files])
    except sheets.UploadError as e:
        raise HTTPException(e.status, str(e))
    except gemma_client.MissingKeyError as e:
        raise HTTPException(500, str(e))
    return JobStarted(job_id=jobs.start(images, review))


@app.get("/jobs/{job_id}")
def job(job_id: str) -> ReadJob:
    found = jobs.get(job_id)
    if not found:
        raise HTTPException(404, "This reading is no longer available. Read the drawings again.")
    return found


@app.get("/images/{image_id}")
def image(image_id: str) -> Response:
    """The preview of one sheet."""
    preview = sheets.get_preview(image_id)
    if not preview:
        raise HTTPException(404, "This image is no longer available.")
    return Response(preview, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@app.post("/quantities")
def quantities(request: QuantitiesRequest) -> Boq:
    """Calculate only; never calls Gemma."""
    return compute_boq(request.extraction, request.labels, request.rates)


if config.STATIC_DIR.is_dir():  # last, so the API routes win
    app.mount("/", StaticFiles(directory=config.STATIC_DIR, html=True))
