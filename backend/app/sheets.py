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
PREVIEW_SIDE_PX = 1600
MAX_PREVIEWS = 200

_pdf_lock = threading.Lock()  # pdfium is not thread-safe
_previews: OrderedDict[str, bytes] = OrderedDict()
_previews_lock = threading.Lock()


class SheetImage(NamedTuple):
    name: str
    data: bytes


class UploadError(Exception):
    """An upload that can't be used. `status` is the HTTP status to answer with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _pdf_pages(name: str, data: bytes, room: int) -> list[bytes]:
    """Every page as a PNG with its long side at the image limit."""
    pages = []
    try:
        with _pdf_lock, pdfium.PdfDocument(data) as pdf:
            if len(pdf) > room:
                raise UploadError(413, f"Too many sheets: the limit is {MAX_SHEETS} at a time.")
            for page in pdf:
                image = page.render(scale=config.MAX_IMAGE_SIDE_PX / max(page.get_size())).to_pil()
                out = io.BytesIO()
                image.save(out, "PNG")
                pages.append(out.getvalue())
    except pdfium.PdfiumError as e:
        raise UploadError(400, f"{name} can't be opened. It may be damaged or password-protected.") from e
    return pages


def split(files: list[tuple[str, bytes]]) -> list[SheetImage]:
    """One sheet per image and per PDF page. Files with the same name are numbered."""
    sheets: list[SheetImage] = []
    seen: dict[str, int] = {}
    for original, data in files:
        seen[original] = seen.get(original, 0) + 1
        name = original if seen[original] == 1 else f"{original} ({seen[original]})"
        if not data:
            raise UploadError(400, f"{name} is empty.")
        if len(data) > MAX_FILE_MB * 1024 * 1024:
            raise UploadError(413, f"{name} is larger than {MAX_FILE_MB} MB.")
        if data.startswith(b"%PDF"):
            pages = _pdf_pages(name, data, MAX_SHEETS - len(sheets))
            sheets.extend(SheetImage(f"{name} p{i}", page) for i, page in enumerate(pages, 1))
        else:
            sheets.append(SheetImage(name, data))
        if len(sheets) > MAX_SHEETS:
            raise UploadError(413, f"Too many sheets: the limit is {MAX_SHEETS} at a time.")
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
