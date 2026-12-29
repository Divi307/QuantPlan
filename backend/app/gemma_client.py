"""Every call to Gemma: image preparation, retries, JSON parsing, cache and logs."""
import hashlib
import io
import json
import math
import os
import re
import threading
import time
from datetime import datetime
from typing import Callable, TypeVar

from google import genai
from google.genai import errors, types
from PIL import Image, ImageOps
from pydantic import BaseModel

from app import config, prompts
from app.schemas import ExtractionResult, ReviewResult

T = TypeVar("T", bound=BaseModel)

# Called with (step, text) while a sheet is read. Steps: "sending", "thinking" and "writing" (with all the
# text so far), "busy" and "limit" (with the seconds until the next try); the agent adds "checking" and "relook".
Update = Callable[[str, str], None]


def no_update(step: str, text: str) -> None:
    pass


BUSY_WAITS_S = (5, 15, 30)  # the free endpoint often answers 503
MAX_LIMIT_WAITS = 4  # the free per-minute limit is easily reached with several sheets
MAX_LIMIT_WAIT_S = 65

_client: genai.Client | None = None
_client_lock = threading.Lock()
_extras_on = True  # JSON mode and thinking; switched off if the model refuses them
_cache: dict[str, ExtractionResult] = {}


class MissingKeyError(RuntimeError):
    """No API key is set, so no sheet can be read."""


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


def _generation_config() -> types.GenerateContentConfig:
    if not _extras_on:
        return types.GenerateContentConfig(temperature=0)
    thinking = types.ThinkingConfig(thinking_level="high", include_thoughts=True) if config.ENABLE_THINKING else None
    return types.GenerateContentConfig(
        temperature=0, response_mime_type="application/json", thinking_config=thinking)


def _limit_wait(error: errors.ClientError) -> int | None:
    """Seconds to wait after a 429, as asked by the API. None if waiting won't help (a daily limit)."""
    details = str(error.details)
    if "PerDay" in details:
        return None
    asked = re.search(r"'retryDelay': '([\d.]+)s'", details)
    seconds = math.ceil(float(asked.group(1))) if asked else 30
    return seconds if seconds <= MAX_LIMIT_WAIT_S else None


def _generate(png: bytes, prompt: str, on_update: Update) -> str:
    """One answer from Gemma, streamed; waits and tries again while the servers are busy."""
    global _extras_on
    client = _get_client()
    contents = [types.Part.from_bytes(data=png, mime_type="image/png"), prompt]
    waits = iter(BUSY_WAITS_S)
    limit_waits = 0
    while True:
        extras_used = _extras_on
        thoughts, answer = "", ""
        on_update("sending", "")
        try:
            for chunk in client.models.generate_content_stream(
                    model=config.GEMMA_MODEL, contents=contents, config=_generation_config()):
                content = chunk.candidates[0].content if chunk.candidates else None
                for part in (content.parts if content else None) or []:
                    if part.thought:
                        thoughts += part.text or ""
                        on_update("thinking", thoughts)
                    elif part.text:
                        answer += part.text
                        on_update("writing", answer)
            return answer
        except errors.ServerError:
            wait = next(waits, None)
            if wait is None:
                raise
            on_update("busy", str(wait))
            time.sleep(wait)
        except errors.ClientError as e:
            if e.code == 429:
                wait = _limit_wait(e)
                limit_waits += 1
                if wait is None or limit_waits > MAX_LIMIT_WAITS:
                    raise
                on_update("limit", str(wait))
                time.sleep(wait)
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


def _ask(kind: str, image_bytes: bytes, prompt: str, shape: type[T], on_update: Update) -> T:
    png = prepare_image(image_bytes)
    question = prompt
    error = ""
    for attempt in (1, 2):
        text = _generate(png, question, on_update)
        _log(kind, attempt, text)
        try:
            return shape.model_validate(json.loads(strip_to_json(text)))
        except ValueError as e:  # covers bad JSON and a wrong shape
            error = str(e)[:1000]
            question = (f"{prompt}\n\nYour last reply was not valid: {error}\n"
                        "Reply again with ONLY the corrected JSON object.")
    raise ValueError(f"Gemma's reply was not valid JSON twice: {error}")


def extract(image_bytes: bytes, use_cache: bool = True, on_update: Update = no_update) -> ExtractionResult:
    key = hashlib.sha256(image_bytes).hexdigest()
    if use_cache and key in _cache:
        return _cache[key]
    result = _ask("extract", image_bytes, prompts.extraction_prompt(), ExtractionResult, on_update)
    if use_cache:
        _cache[key] = result
    return result


def review(image_bytes: bytes, previous: ExtractionResult, problems: list[str],
           on_update: Update = no_update) -> ReviewResult:
    prompt = prompts.review_prompt(previous.model_dump_json(indent=2), problems)
    return _ask("review", image_bytes, prompt, ReviewResult, on_update)


def timed_extract(image_bytes: bytes) -> tuple[ExtractionResult, float]:
    """An uncached reading and how many seconds it took."""
    start = time.perf_counter()
    result = extract(image_bytes, use_cache=False)
    return result, time.perf_counter() - start
