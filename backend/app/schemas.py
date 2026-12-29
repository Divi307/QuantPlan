"""All JSON shapes used by the app."""
import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

LabelType = Literal["wall", "door", "window", "slab"]
WallKind = Literal["external", "internal"]


class DetectedLabel(BaseModel):
    """What Gemma saw for a tag. Sizes are None unless written on the drawing."""
    type: LabelType
    wall_kind: WallKind | None = None
    material: str | None = None
    thickness_mm: float | None = None
    height_mm: float | None = None
    width_mm: float | None = None


class LabelDef(DetectedLabel):
    """A complete tag, used by calc. `assumed` lists fields filled from standard sizes."""
    assumed: list[str] = []


Labels = dict[str, LabelDef]


class Rates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brick_per_nos: float
    cement_per_bag: float
    sand_per_m3: float
    aggregate_per_m3: float
    steel_per_kg: float
    door_per_nos: float
    window_per_nos: float


class Norms(BaseModel):
    bricks_per_m3: float
    mortar_m3_per_m3_brickwork: float
    mortar_cement_sand_ratio: list[float]
    concrete_mix_ratio: list[float]
    dry_volume_factor_mortar: float
    dry_volume_factor_concrete: float
    cement_bag_m3: float
    steel_kg_per_m3_slab: float


class WallItem(BaseModel):
    label: str
    length_mm: float
    source_text: str = ""
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None  # set by Python when merging


class OpeningItem(BaseModel):
    label: str
    count: int = Field(ge=0)
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None


class SlabItem(BaseModel):
    label: str
    length_mm: float | None = None
    width_mm: float | None = None
    area_m2: float | None = None
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None


class ExtractionResult(BaseModel):
    sheet_kind: str = "floor_plan"
    summary: str = ""
    scale_note: str = ""
    labels: dict[str, DetectedLabel] = {}
    walls: list[WallItem] = []
    openings: list[OpeningItem] = []
    slabs: list[SlabItem] = []
    warnings: list[str] = []


class ReviewResult(BaseModel):
    decision: str = "kept"
    notes: list[str] = []
    reading: ExtractionResult


class BoqItem(BaseModel):
    item: str
    unit: str
    qty: float
    rate: float
    amount: float


class Boq(BaseModel):
    items: list[BoqItem]
    breakdown: dict[str, float]
    total_cost: float


class Sheet(BaseModel):
    """A sheet that was read."""
    id: str
    name: str
    file: str
    page: int | None = None  # only for PDFs, like `pages`, the number of pages in the file
    pages: int | None = None
    kind: str = ""
    summary: str = ""
    steps: list[str] = []
    image: str = ""  # id of the preview, "" if there is none
    _reading: ExtractionResult = PrivateAttr()  # for merging, never sent


class Project(BaseModel):
    extraction: ExtractionResult
    labels: Labels
    sheets: list[Sheet]


class Found(BaseModel):
    """What Gemma has read so far. `openings` counts tags while reading, and doors and windows at the end."""
    tags: int = 0
    walls: int = 0
    openings: int = 0
    slabs: int = 0


class SheetProgress(BaseModel):
    id: str = Field(default_factory=lambda: secrets.token_urlsafe(8))
    name: str
    file: str = ""
    page: int | None = None
    pages: int | None = None
    state: Literal["waiting", "reading", "done", "failed"] = "waiting"
    percent: int = 0
    activity: str = "Waiting for its turn"
    found: Found = Found()
    error: str = ""  # why it could not be read


class ReadJob(BaseModel):
    """A queue of sheets. `project` holds the sheets read so far, in the order they were finished."""
    status: Literal["running", "done"] = "running"
    sheets: list[SheetProgress] = []
    project: Project | None = None


class PdfInfo(BaseModel):
    pages: int


class JobStarted(BaseModel):
    job_id: str


class QuantitiesRequest(BaseModel):
    extraction: ExtractionResult
    labels: Labels
    rates: Rates
