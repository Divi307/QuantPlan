"""Turn uploaded files into sheets (one image each), and keep a preview of every sheet."""
import io
import secrets
import threading
from collections import OrderedDict
from typing import NamedTuple

import pypdfium2 as pdfium

from app import config
from app.gemma_client import prepare_image

MAX_FILE_MB = 15
MAX_SHEETS = 30
TOO_MANY = f"Too many drawings: the limit is {MAX_SHEETS} in one calculation. Remove some, or choose fewer PDF pages."
PREVIEW_SIDE_PX = 1600
MAX_PREVIEWS = 200

_pdf_lock = threading.Lock()  # pdfium is not thread-safe
_previews: OrderedDict[str, bytes] = OrderedDict()
_previews_lock = threading.Lock()


class SheetImage(NamedTuple):
    file: str
    data: bytes
    page: int | None = None  # only for PDFs, like `pages`, the number of pages in the file
    pages: int | None = None

    @property
    def name(self) -> str:
        return f"{self.file} p{self.page}" if self.page else self.file


class UploadError(Exception):
    """An upload that can't be used. `status` is the HTTP status to answer with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _open_pdf(name: str, data: bytes) -> pdfium.PdfDocument:
    """Call with the lock held."""
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise UploadError(400, f"{name} can't be opened. It may be damaged or password-protected.") from e


def _check_size(name: str, data: bytes) -> None:
    if not data:
        raise UploadError(400, f"{name} is empty.")
    if len(data) > MAX_FILE_MB * 1024 * 1024:
        raise UploadError(413, f"{name} is larger than {MAX_FILE_MB} MB.")


def count_pages(name: str, data: bytes) -> int:
    _check_size(name, data)
    with _pdf_lock, _open_pdf(name, data) as pdf:
        return len(pdf)


def _pdf_sheets(name: str, data: bytes, chosen: list[int], room: int) -> list[SheetImage]:
    """The chosen pages, or all, as PNGs with their long side at the image limit."""
    sheets = []
    with _pdf_lock, _open_pdf(name, data) as pdf:
        total = len(pdf)
        numbers = sorted(set(chosen)) or range(1, total + 1)
        for number in numbers:
            if not 1 <= number <= total:
                raise UploadError(400, f"{name} has {total} page{'' if total == 1 else 's'}, so there is no page {number}.")
        if len(numbers) > room:
            raise UploadError(413, TOO_MANY)
        try:
            for number in numbers:
                page = pdf[number - 1]
                image = page.render(scale=config.MAX_IMAGE_SIDE_PX / max(page.get_size())).to_pil()
                out = io.BytesIO()
                image.save(out, "PNG")
                sheets.append(SheetImage(name, out.getvalue(), number, total))
        except pdfium.PdfiumError as e:
            raise UploadError(400, f"A page of {name} can't be opened. The file may be damaged.") from e
    return sheets


def split(files: list[tuple[str, bytes]], room: int = MAX_SHEETS, pages: list[list[int]] | None = None) -> list[SheetImage]:
    """One sheet per image and per PDF page, at most `room`. Files with the same name are numbered.
    `pages` has the chosen pages of every file; an empty list means all."""
    if pages is None:
        pages = [[]] * len(files)
    if len(pages) != len(files):
        raise UploadError(400, "The choice of pages doesn't match the files.")
    sheets: list[SheetImage] = []
    seen: dict[str, int] = {}
    for (original, data), chosen in zip(files, pages):
        seen[original] = seen.get(original, 0) + 1
        name = original if seen[original] == 1 else f"{original} ({seen[original]})"
        _check_size(name, data)
        if data.startswith(b"%PDF"):
            sheets.extend(_pdf_sheets(name, data, chosen, room - len(sheets)))
        else:
            sheets.append(SheetImage(name, data))
        if len(sheets) > room:
            raise UploadError(413, TOO_MANY)
    return sheets


def save_preview(data: bytes) -> str:
    """Keep a smaller copy for the page. Returns its id, or "" if this is not an image."""
    try:
        preview = prepare_image(data, PREVIEW_SIDE_PX)
    except Exception:  # Pillow raises many types; reading the sheet reports the real problem
        return ""
    preview_id = secrets.token_urlsafe(16)
    with _previews_lock:
        _previews[preview_id] = preview
        while len(_previews) > MAX_PREVIEWS:
            _previews.popitem(last=False)
    return preview_id


def get_preview(preview_id: str) -> bytes | None:
    return _previews.get(preview_id)
