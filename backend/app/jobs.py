"""Read drawings in the background: a reading can take longer than one web request may last."""
import secrets
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from app import agent, sheets
from app.labels import merge_sheets, resolve_labels
from app.progress import Tracker
from app.schemas import Found, Project, ReadJob, Sheet, SheetProgress
from app.sheets import SheetImage

PARALLEL_CALLS = 3
MAX_FINISHED_JOBS = 50

_gemma_pool = ThreadPoolExecutor(max_workers=PARALLEL_CALLS)  # shared, so the limit covers all jobs
_jobs: OrderedDict[str, ReadJob] = OrderedDict()
_jobs_lock = threading.Lock()


def _read_one(image: SheetImage, review: bool, progress: SheetProgress) -> Sheet:
    progress.state = "reading"
    preview = sheets.save_preview(image.data)
    try:
        reading, steps = agent.read_sheet(image.data, review, Tracker(progress))
    except Exception as e:  # one bad sheet must not lose the others
        progress.activity = "Could not be read"
        progress.percent = 100
        progress.state = "failed"
        return Sheet(name=image.name, ok=False, error=str(e)[:300], image=preview)
    sheet = Sheet(name=image.name, ok=True, kind=reading.sheet_kind, summary=reading.summary,
                  steps=steps, image=preview)
    sheet._reading = reading
    progress.found = Found(tags=len(reading.labels), walls=len(reading.walls), slabs=len(reading.slabs),
                           openings=sum(o.count for o in reading.openings))
    progress.activity = "Read"
    progress.percent = 100
    progress.state = "done"
    return sheet


def _run(job: ReadJob, images: list[SheetImage], review: bool) -> None:
    try:
        futures = [_gemma_pool.submit(_read_one, image, review, progress)
                   for image, progress in zip(images, job.sheets)]
        results = [f.result() for f in futures]
        good = [(s.name, s._reading) for s in results if s.ok]
        if good:
            extraction = merge_sheets(good)
            job.project = Project(extraction=extraction, labels=resolve_labels(extraction), sheets=results)
            job.status = "done"
        else:
            job.error = "No sheet could be read. " + " | ".join(f"{s.name}: {s.error}" for s in results)
            job.status = "failed"
    except Exception as e:  # never leave the page polling a job that has died
        job.error = f"Reading stopped: {str(e)[:300]}"
        job.status = "failed"


def start(images: list[SheetImage], review: bool) -> str:
    job = ReadJob(sheets=[SheetProgress(name=image.name) for image in images])
    job_id = secrets.token_urlsafe(16)
    with _jobs_lock:
        _jobs[job_id] = job
        finished = [key for key, j in _jobs.items() if j.status != "running"]
        for key in finished[:-MAX_FINISHED_JOBS]:
            del _jobs[key]
    threading.Thread(target=_run, args=(job, images, review), daemon=True).start()
    return job_id


def get(job_id: str) -> ReadJob | None:
    return _jobs.get(job_id)
