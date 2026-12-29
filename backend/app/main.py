"""The HTTP routes: read drawings, then calculate quantities and cost. Also serves the built page."""
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter, ValidationError

from app import config, gemma_client, jobs, sheets
from app.calc import ASSUMPTIONS, NORMS, compute_boq
from app.labels import load_standard_sizes
from app.schemas import Boq, JobStarted, PdfInfo, QuantitiesRequest, Rates, ReadJob


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    jobs.stop_all()  # drawings that are still in the queue would keep the server from closing


app = FastAPI(title="QuantPlan", lifespan=lifespan)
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
    return {"rates": load_default_rates(), "norms": NORMS, "standard_sizes": load_standard_sizes(),
            "assumptions": ASSUMPTIONS}


@app.post("/pdf")
def pdf(file: UploadFile = File(...)) -> PdfInfo:
    """How many pages a PDF has, so that the user can choose some of them."""
    name = file.filename or "The PDF"
    data = file.file.read(sheets.MAX_FILE_MB * 1024 * 1024 + 1)
    try:
        return PdfInfo(pages=sheets.count_pages(name, data))
    except sheets.UploadError as e:
        raise HTTPException(e.status, str(e))


@app.post("/read", status_code=202)
def read(files: list[UploadFile] = File(...), review: bool = Form(True), job_id: str = Form(""),
         pages: str = Form("")) -> JobStarted:
    """Queue drawings for Gemma, in a new job or in an earlier one. GET /jobs/{job_id} tells how far it is.
    `pages` is JSON: for every file the PDF pages to read, or [] for all."""
    if job_id:
        job(job_id)  # 404 if it is gone
    limit = sheets.MAX_FILE_MB * 1024 * 1024 + 1  # one byte more shows that a file is too large
    try:
        chosen = TypeAdapter(list[list[int]]).validate_json(pages) if pages else None
        gemma_client.check_key()
        images = sheets.split([(f.filename or "drawing", f.file.read(limit)) for f in files], jobs.room(job_id), chosen)
    except ValidationError:
        raise HTTPException(400, "The choice of pages can't be understood.")
    except sheets.UploadError as e:
        raise HTTPException(e.status, str(e))
    except gemma_client.MissingKeyError as e:
        raise HTTPException(500, str(e))
    return JobStarted(job_id=jobs.add(images, review, job_id))


@app.get("/jobs/{job_id}")
def job(job_id: str) -> ReadJob:
    found = jobs.get(job_id)
    if not found:
        raise HTTPException(404, "This reading is no longer available. Read the drawings again.")
    return found


@app.delete("/jobs/{job_id}/sheets/{sheet_id}")
def remove_sheet(job_id: str, sheet_id: str) -> ReadJob:
    """Take a drawing out of the job, and stop Gemma if it is being read."""
    job(job_id)
    if not jobs.remove(job_id, sheet_id):
        raise HTTPException(404, "This drawing is no longer in the queue.")
    return job(job_id)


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
    return compute_boq(request.extraction, request.labels, request.rates, modules=request.modules,
                       assumptions=request.assumptions)


if config.STATIC_DIR.is_dir():  # last, so the API routes win
    app.mount("/", StaticFiles(directory=config.STATIC_DIR, html=True))
