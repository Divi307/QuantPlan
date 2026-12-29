"""Turn Gemma's streamed reply into live progress for one sheet. No API calls."""
import math
import re

from app.schemas import Found, SheetProgress

# The parts of the JSON reply, in the order Gemma writes them: name, percent when it starts, activity.
SECTIONS = [
    ("sheet_kind", 30, "Describing the sheet"),
    ("labels", 40, "Reading tags"),
    ("walls", 52, "Reading walls"),
    ("openings", 74, "Counting doors and windows"),
    ("slabs", 84, "Reading slabs"),
    ("columns", 87, "Looking for columns"),
    ("rooms", 88, "Reading rooms"),
    ("warnings", 90, "Writing notes"),
]
SECTION_KEY = re.compile(r'"(' + "|".join(name for name, _, _ in SECTIONS) + r')"\s*:')
TAG = re.compile(r'"([^"]+)"\s*:\s*\{\s*"type"\s*:\s*"\w')
# Needs the character after the number, so a half-written one is not shown.
WALL = re.compile(r'"label"\s*:\s*"([^"]+)"\s*,\s*"length_mm"\s*:\s*([\d.]+)\s*[,}]')
OPENING = re.compile(r'"label"\s*:\s*"([^"]+)"(?:\s*,\s*"count"\s*:\s*(\d+)\s*[,}])?')
SLAB = re.compile(r'"label"\s*:\s*"([^"]+)"')

THINKING_FROM, THINKING_TO = 10, 28


def _sections(reply: str) -> dict[str, str]:
    """The text written so far for each part of the reply."""
    marks = list(SECTION_KEY.finditer(reply))
    ends = [m.start() for m in marks[1:]] + [len(reply)]
    return {m.group(1): reply[m.end():end] for m, end in zip(marks, ends)}


def _last_sentence(thoughts: str) -> str:
    """The last sentence that is complete, without Markdown."""
    plain = re.sub(r"\s+", " ", re.sub(r"\*\*.*?\*\*|[*#`]", " ", thoughts)).strip()
    sentences = re.findall(r"[^.!?]+(?:[.!?](?!\s|$)[^.!?]*)*[.!?](?=\s|$)", plain)
    return sentences[-1].strip()[:160] if sentences else ""


class Tracker:
    """Receives a sheet's updates and keeps its SheetProgress current."""

    def __init__(self, sheet: SheetProgress):
        self.sheet = sheet
        self.looking_again = False
        self.planning = False

    def __call__(self, step: str, text: str = "") -> None:
        if step == "planning":
            self.planning = True
            self._show("Choosing the work", 97)
        elif self.planning:  # its reply is not a reading
            pass
        elif step == "sending":
            self._show("Looking again" if self.looking_again else "Sending the drawing to Gemma", 5)
        elif step == "thinking":
            sentence = _last_sentence(text)
            moved = 1 - math.exp(-len(text) / 4000)  # nobody knows how long it will think: slow down, never stop
            self._show(f"Thinking: {sentence}" if sentence else "Gemma is thinking",
                       THINKING_FROM + moved * (THINKING_TO - THINKING_FROM))
        elif step == "writing":
            self._writing(text)
        elif step == "busy":
            self._show(f"Gemma's servers are busy. Trying again in {text} s", 0)
        elif step == "limit":
            self._show(f"Gemma's rate limit is reached. Trying again in {text} s", 0)
        elif step == "checking":
            self._show("Checking the reading", 93)
        elif step == "relook":
            self.looking_again = True
            self._show(f"Looking again: {text}", 95)

    def _show(self, activity: str, percent: float) -> None:
        self.sheet.activity = activity
        self.sheet.percent = max(self.sheet.percent, int(percent))

    def _writing(self, reply: str) -> None:
        parts = _sections(reply)
        if not parts:
            return
        tags = TAG.findall(parts.get("labels", ""))
        walls = WALL.findall(parts.get("walls", ""))
        openings = OPENING.findall(parts.get("openings", ""))
        slabs = SLAB.findall(parts.get("slabs", ""))
        current = list(parts)[-1]
        percent, activity = next((p, a) for name, p, a in SECTIONS if name == current)

        latest = ""
        if current == "labels" and tags:
            latest = tags[-1]
        elif current == "walls" and walls:
            latest = f"{walls[-1][0]}, {float(walls[-1][1]):g} mm"
        elif current == "openings":
            counted = [(label, count) for label, count in openings if count]
            latest = f"{counted[-1][0]} × {counted[-1][1]}" if counted else ""

        if not self.looking_again:  # keep the first counts on screen while Gemma writes a second reading
            self.sheet.found = Found(tags=len(tags), walls=len(walls), openings=len(openings), slabs=len(slabs))
        prefix = "Looking again. " if self.looking_again else ""
        self._show(prefix + activity + (f": {latest}" if latest else ""), 95 if self.looking_again else percent)
