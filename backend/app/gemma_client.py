"""Every call to Gemma: image preparation, retries, JSON parsing, cache and logs."""
import asyncio
import hashlib
import io
import json
import math
import os
import re
import threading
import time
from concurrent.futures import CancelledError, Future
from datetime import datetime
from typing import Callable, Coroutine, TypeVar

import httpx2
from google import genai
from google.genai import errors, types
from PIL import Image, ImageOps
from pydantic import BaseModel

from app import config, prompts
from app.schemas import ExtractionResult, ReviewResult, WorkPlan

T = TypeVar("T", bound=BaseModel)

# Called with (step, text) while a sheet is read. Steps: "sending", "thinking" and "writing" (with all the
# text so far), "busy" and "limit" (with the seconds until the next try); the agent adds "checking" and "relook",
# and the queue "planning".
Update = Callable[[str, str], None]


def no_update(step: str, text: str) -> None:
    pass


BUSY_WAITS_S = (5, 15, 30)  # the free endpoint often answers 503
MAX_LIMIT_WAITS = 4  # the free per-minute limit is easily reached with several sheets
MAX_LIMIT_WAIT_S = 65
NO_ANSWER_S = 120  # without a first word from Gemma; then the drawing is sent again

_client: genai.Client | None = None
_client_lock = threading.Lock()
_extras_on = True  # JSON mode and thinking; switched off if the model refuses them
_cache: dict[str, ExtractionResult] = {}
_plans: dict[str, WorkPlan] = {}  # by the hash of the reading


class MissingKeyError(RuntimeError):
    """No API key is set, so no sheet can be read."""


class Removed(Exception):
    """The user removed the drawing while it was being read."""


class NoAnswer(Exception):
    """Gemma's servers stayed silent."""


class TookTooLong(Exception):
    """Gemma worked on one sheet for longer than allowed."""

    def __init__(self) -> None:
        super().__init__(f"Gemma took longer than {config.READ_LIMIT_S // 60} minutes, so the reading was stopped. "
                         "A sharper picture, or one part of the drawing at a time, may work.")


class BadReply(ValueError):
    """Gemma answered, but not with a usable reading."""


BUSY_ERRORS = (errors.ServerError, httpx2.TransportError, NoAnswer)

_loop: asyncio.AbstractEventLoop | None = None


def _get_loop() -> asyncio.AbstractEventLoop:
    """The event loop of all requests, in a thread of its own. Only there can a running request be cancelled."""
    global _loop
    with _client_lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, daemon=True).start()
        return _loop


class Control:
    """Holds one sheet's remaining time, and lets another thread stop its reading at any moment."""

    def __init__(self, limit_s: float | None = None):
        self.left_s = config.READ_LIMIT_S if limit_s is None else limit_s
        self._removed = threading.Event()
        self._request: Future | None = None

    @property
    def removed(self) -> bool:
        return self._removed.is_set()

    def remove(self) -> None:
        self._removed.set()
        if request := self._request:
            request.cancel()

    def check(self) -> None:
        if self.removed:
            raise Removed

    def sleep(self, seconds: float) -> None:
        self._removed.wait(seconds)
        self.check()

    def run(self, request: Coroutine[None, None, str]) -> str:
        """Wait for a request, unless the drawing is removed first."""
        self._request = asyncio.run_coroutine_threadsafe(request, _get_loop())
        if self.removed:  # just before the line above
            self._request.cancel()
        try:
            return self._request.result()
        except CancelledError:
            raise Removed from None
        finally:
            self._request = None


def check_key() -> str:
    """The API key, read at call time so a key added after startup works."""
    key = os.getenv("GEMINI_API_KEY") or config.GEMINI_API_KEY
    if not key:
        raise MissingKeyError("GEMINI_API_KEY is not set. Put it in backend/.env "
                              "(or in the container's environment) and try again.")
    return key


def _get_client() -> genai.Client:
    global _client
    with _client_lock:
        if _client is None:
            _client = genai.Client(api_key=check_key())
        return _client


def prepare_image(image_bytes: bytes, side: int = config.MAX_IMAGE_SIDE_PX) -> bytes:
    """Upright, RGB, at most `side` pixels on the long side; PNG keeps thin text sharp."""
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    image.thumbnail((side, side), Image.Resampling.LANCZOS)  # never enlarges
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _generation_config(quick: bool) -> types.GenerateContentConfig:
    if not _extras_on:
        return types.GenerateContentConfig(temperature=0)
    thinking = None
    if quick:  # "minimal" is off for Gemma 4; without it, Gemma thinks until its time is up
        thinking = types.ThinkingConfig(thinking_level="minimal")
    elif config.ENABLE_THINKING:
        thinking = types.ThinkingConfig(thinking_level="high", include_thoughts=True)
    return types.GenerateContentConfig(
        temperature=0, response_mime_type="application/json", thinking_config=thinking)


def _is_daily_limit(error: Exception) -> bool:
    return isinstance(error, errors.ClientError) and error.code == 429 and "PerDay" in str(error.details)


def _limit_wait(error: errors.ClientError) -> int:
    """Seconds to wait after a 429, as asked by the API."""
    asked = re.search(r"'retryDelay': '([\d.]+)s'", str(error.details))
    return min(math.ceil(float(asked.group(1))) if asked else 30, MAX_LIMIT_WAIT_S)


def worth_retrying(error: Exception) -> bool:
    """True if the same drawing may well be read later: nothing is wrong with it."""
    if isinstance(error, errors.ClientError):
        return error.code == 429 and not _is_daily_limit(error)
    return isinstance(error, (*BUSY_ERRORS, BadReply))


def reason(error: Exception) -> str:
    """Why a drawing could not be read, for the user."""
    if _is_daily_limit(error):
        return "The daily limit of the Gemma API is used up. Try again tomorrow."
    return str(error)[:300] or type(error).__name__


async def _stream(contents: list, on_update: Update, control: Control, quick: bool) -> str:
    """One streamed answer. The sheet's time runs from Gemma's first words."""
    clock = asyncio.get_running_loop().time
    thoughts, answer = "", ""
    accepted: float | None = None
    timer = asyncio.timeout(min(NO_ANSWER_S, config.PLAN_LIMIT_S) if quick else NO_ANSWER_S)
    try:
        async with timer:
            async for chunk in await _get_client().aio.models.generate_content_stream(
                    model=config.GEMMA_MODEL, contents=contents, config=_generation_config(quick)):
                if accepted is None:
                    accepted = clock()
                    timer.reschedule(accepted + control.left_s)
                content = chunk.candidates[0].content if chunk.candidates else None
                for part in (content.parts if content else None) or []:
                    if part.thought:
                        thoughts += part.text or ""
                        on_update("thinking", thoughts)
                    elif part.text:
                        answer += part.text
                        on_update("writing", answer)
        return answer
    except TimeoutError:
        if not timer.expired():
            raise
        raise (NoAnswer() if accepted is None else TookTooLong()) from None
    finally:
        if accepted is not None:
            control.left_s -= clock() - accepted


def _generate(png: bytes | None, prompt: str, on_update: Update, control: Control, quick: bool) -> str:
    """One answer from Gemma; waits and tries again while the servers are busy. `quick` gives up almost at once."""
    global _extras_on
    contents = [types.Part.from_bytes(data=png, mime_type="image/png"), prompt] if png else [prompt]
    waits = iter(() if quick else BUSY_WAITS_S)
    max_limit_waits = 1 if quick else MAX_LIMIT_WAITS
    limit_waits = 0
    while True:
        extras_used = _extras_on
        on_update("sending", "")
        try:
            return control.run(_stream(contents, on_update, control, quick))
        except BUSY_ERRORS:
            wait = next(waits, None)
            if wait is None:
                raise
            on_update("busy", str(wait))
            control.sleep(wait)
        except errors.ClientError as e:
            if e.code == 429:
                limit_waits += 1
                if _is_daily_limit(e) or limit_waits > max_limit_waits:
                    raise
                wait = _limit_wait(e)
                on_update("limit", str(wait))
                control.sleep(wait)
                continue
            if e.code != 400 or not extras_used:
                raise
            _extras_on = False


def strip_to_json(text: str) -> str:
    """The JSON part of a reply, without code fences or text around it."""
    text = re.sub(r"```(?:json)?", "", text)
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    end = max(text.rfind("}"), text.rfind("]"))
    if not starts or end < min(starts):
        return text.strip()
    return text[min(starts):end + 1]


def _log(kind: str, attempt: int, text: str) -> None:
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    (config.LOG_DIR / f"{stamp}_{kind}_attempt{attempt}.txt").write_text(text, encoding="utf-8")


def _ask(kind: str, image_bytes: bytes | None, prompt: str, shape: type[T], on_update: Update,
         control: Control | None, quick: bool = False) -> T:
    control = control or Control()
    try:
        png = prepare_image(image_bytes) if image_bytes is not None else None
    except Exception as e:  # Pillow raises many types
        raise ValueError("This file is not a picture that can be opened. It may be damaged.") from e
    question = prompt
    error = ""
    for attempt in (1, 2):
        text = _generate(png, question, on_update, control, quick)
        _log(kind, attempt, text)
        try:
            return shape.model_validate(json.loads(strip_to_json(text)))
        except ValueError as e:  # covers bad JSON and a wrong shape
            error = str(e)[:1000]
            question = (f"{prompt}\n\nYour last reply was not valid: {error}\n"
                        "Reply again with ONLY the corrected JSON object.")
    raise BadReply(f"Gemma's reply was not valid JSON twice: {error}")


def extract(image_bytes: bytes, use_cache: bool = True, on_update: Update = no_update,
            control: Control | None = None) -> ExtractionResult:
    key = hashlib.sha256(image_bytes).hexdigest()
    if use_cache and key in _cache:
        return _cache[key]
    result = _ask("extract", image_bytes, prompts.extraction_prompt(), ExtractionResult, on_update, control)
    if use_cache:
        _cache[key] = result
    return result


def review(image_bytes: bytes, previous: ExtractionResult, problems: list[str],
           on_update: Update = no_update, control: Control | None = None) -> ReviewResult:
    prompt = prompts.review_prompt(previous.model_dump_json(indent=2), problems)
    return _ask("review", image_bytes, prompt, ReviewResult, on_update, control)


def choose_work(reading: ExtractionResult, on_update: Update = no_update, control: Control | None = None) -> WorkPlan:
    """Which work the drawing needs. Text only, and it gives up quickly: the rules can choose too."""
    prompt = prompts.work_prompt(reading.model_dump_json(exclude_none=True))
    key = hashlib.sha256(prompt.encode()).hexdigest()
    if key not in _plans:
        control = control or Control()
        control.left_s = config.PLAN_LIMIT_S
        _plans[key] = _ask("work", None, prompt, WorkPlan, on_update, control, quick=True)
    return _plans[key]


def timed_extract(image_bytes: bytes) -> tuple[ExtractionResult, float]:
    """An uncached reading and how many seconds it took."""
    start = time.perf_counter()
    result = extract(image_bytes, use_cache=False)
    return result, time.perf_counter() - start
