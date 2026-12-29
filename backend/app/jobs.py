"""The queue: read drawings in the background, each on its own, until they are read, refused or removed."""
import secrets
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from app import agent, gemma_client, sheets, work
from app.gemma_client import Control
from app.labels import merge_sheets, resolve_labels
from app.progress import Tracker
from app.schemas import ExtractionResult, Found, ModuleChoice, Project, ReadJob, Sheet, SheetProgress
from app.sheets import SheetImage

PARALLEL_CALLS = 3
MAX_FINISHED_JOBS = 50
MAX_BAD_ROUNDS = 3  # times Gemma may answer a sheet with something unusable
PAGE_GONE_S = 600  # without a question from the page; browsers slow down hidden tabs, so don't be hasty

_gemma_pool = ThreadPoolExecutor(max_workers=PARALLEL_CALLS)  # shared, so the limit covers all jobs


class _Turn:
    """One drawing in the queue."""

    def __init__(self, image: SheetImage, review: bool):
        self.image = image
        self.review = review
        self.progress = SheetProgress(name=image.name, file=image.file, page=image.page, pages=image.pages)
        self.control = Control()
        self.preview: str | None = None
        self.bad_rounds = 0


class _Job:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.turns: dict[str, _Turn] = {}  # by sheet id
        self.read: list[Sheet] = []  # in the order they were finished
        self.names: set[str] = set()  # every file name ever used, so that no two files are mixed up
        self.project: Project | None = None
        self.last_seen = time.monotonic()

    @property
    def running(self) -> bool:
        return any(t.progress.state in ("waiting", "reading") for t in list(self.turns.values()))

    def merge(self) -> None:
        """Call with the lock held, after `read` has changed."""
        if not self.read:
            self.project = None
            return
        files = [s.file for s in self.read]
        extraction = merge_sheets([(s.name, s._reading) for s in self.read], files)
        file_labels = {file: resolve_labels(merge_sheets([(s.name, s._reading) for s in self.read if s.file == file]))
                       for file in dict.fromkeys(files)}
        self.project = Project(extraction=extraction, labels=resolve_labels(extraction), file_labels=file_labels,
                               sheets=list(self.read))


_jobs: OrderedDict[str, _Job] = OrderedDict()
_jobs_lock = threading.Lock()


def _fail(turn: _Turn, error: str) -> None:
    turn.progress.error = error
    turn.progress.activity = "Could not be read"
    turn.progress.percent = 100
    turn.progress.state = "failed"


def _take_turn(job: _Job, turn: _Turn) -> None:
    """Try to read one drawing. If Gemma has no time for it, it goes to the back of the queue."""
    if turn.control.removed:
        return
    if time.monotonic() - job.last_seen > PAGE_GONE_S:
        return _fail(turn, "The page was closed, so the reading was stopped.")
    try:
        _read(job, turn)
    except gemma_client.Removed:
        pass
    except Exception as e:  # one bad sheet must not lose the others
        turn.bad_rounds += isinstance(e, gemma_client.BadReply)
        if not gemma_client.worth_retrying(e) or turn.bad_rounds >= MAX_BAD_ROUNDS:
            return _fail(turn, gemma_client.reason(e))
        turn.progress.activity = "Gemma had no time for it. Back in the queue"
        turn.progress.state = "waiting"
        _gemma_pool.submit(_take_turn, job, turn)


def _choose_work(reading: ExtractionResult, tracker: Tracker, control: Control) -> tuple[list[ModuleChoice], str]:
    """The work a drawing needs, and a line about it. Whatever goes wrong here, the reading stays."""
    if not work.is_building(reading):
        return work.verify(reading, None), "Plan: there is nothing to build on this sheet."
    tracker("planning")
    try:
        plan = gemma_client.choose_work(reading, on_update=tracker, control=control)
    except gemma_client.Removed:
        raise
    except Exception:
        plan = None
    choices = work.verify(reading, plan)
    return choices, work.describe(choices, plan is not None)


def _read(job: _Job, turn: _Turn) -> None:
    progress = turn.progress
    progress.state = "reading"
    if turn.preview is None:
        turn.preview = sheets.save_preview(turn.image.data)
    tracker = Tracker(progress)
    reading, steps = agent.read_sheet(turn.image.data, turn.review, tracker, turn.control)
    choices, line = _choose_work(reading, tracker, turn.control)
    sheet = Sheet(id=progress.id, name=progress.name, file=progress.file, page=progress.page,
                  pages=progress.pages, kind=reading.sheet_kind, summary=reading.summary,
                  steps=[*steps, line], work=choices, floor_level=reading.floor_level,
                  electrical_points=reading.electrical_points, image=turn.preview)
    sheet._reading = reading
    with job.lock:
        turn.control.check()
        job.read.append(sheet)
        job.merge()
        progress.found = Found(tags=len(reading.labels), walls=len(reading.walls), slabs=len(reading.slabs),
                               openings=sum(o.count for o in reading.openings))
        progress.activity = "Read"
        progress.percent = 100
        progress.state = "done"


def _free_name(name: str, used: set[str]) -> str:
    number = 2
    free = name
    while free in used:
        free = f"{name} ({number})"
        number += 1
    return free


def room(job_id: str) -> int:
    """How many more sheets fit into a job."""
    job = _jobs.get(job_id)
    return sheets.MAX_SHEETS - (len(job.turns) if job else 0)


def add(images: list[SheetImage], review: bool, job_id: str = "") -> str:
    """Put drawings in the queue of a job, or of a new one. Returns the job's id."""
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            job_id, job = secrets.token_urlsafe(16), _Job()
            _jobs[job_id] = job
            finished = [key for key, j in _jobs.items() if j is not job and not j.running]
            for key in finished[:-MAX_FINISHED_JOBS]:
                del _jobs[key]
    with job.lock:
        job.last_seen = time.monotonic()
        names = {file: _free_name(file, job.names) for file in dict.fromkeys(i.file for i in images)}
        job.names.update(names.values())
        turns = [_Turn(image._replace(file=names[image.file]), review) for image in images]
        job.turns = {**job.turns, **{t.progress.id: t for t in turns}}
    for turn in turns:
        _gemma_pool.submit(_take_turn, job, turn)
    return job_id


def remove(job_id: str, sheet_id: str) -> bool:
    """Take a drawing out of a job and stop its reading. False if it isn't there."""
    job = _jobs[job_id]
    with job.lock:
        turn = job.turns.get(sheet_id)
        if not turn:
            return False
        turn.control.remove()
        job.turns = {key: t for key, t in job.turns.items() if key != sheet_id}
        if any(s.id == sheet_id for s in job.read):
            job.read = [s for s in job.read if s.id != sheet_id]
            job.merge()
    return True


def get(job_id: str) -> ReadJob | None:
    job = _jobs.get(job_id)
    if not job:
        return None
    job.last_seen = time.monotonic()
    with job.lock:
        return ReadJob(status="running" if job.running else "done", project=job.project,
                       sheets=[t.progress.model_copy() for t in job.turns.values()])


def stop_all() -> None:
    for job in list(_jobs.values()):
        for turn in list(job.turns.values()):
            turn.control.remove()
