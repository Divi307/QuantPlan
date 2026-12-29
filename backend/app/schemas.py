"""All JSON shapes used by the app."""
import secrets
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

LabelType = Literal["wall", "door", "window", "slab", "column"]
WallKind = Literal["external", "internal"]
FloorLevel = Literal["ground", "upper", "unknown"]
ModuleName = Literal[
    "brickwork", "slab", "doors_windows", "column", "foundation", "plinth_beam", "ground_floor", "lintel", "roof_beam",
    "plaster", "floor_tiles", "wall_finish", "wiring"]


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

    brick_per_nos: float = Field(ge=0)
    cement_per_bag: float = Field(ge=0)
    sand_per_m3: float = Field(ge=0)
    aggregate_per_m3: float = Field(ge=0)
    steel_per_kg: float = Field(ge=0)
    door_per_nos: float = Field(ge=0)
    window_per_nos: float = Field(ge=0)
    filling_per_m3: float = Field(ge=0)
    tile_per_m2: float = Field(ge=0)
    paint_per_m2: float = Field(ge=0)
    whitewash_per_m2: float = Field(ge=0)
    wire_per_m: float = Field(ge=0)
    conduit_per_m: float = Field(ge=0)
    point_fittings_per_nos: float = Field(ge=0)
    distribution_board_per_nos: float = Field(ge=0)


class Norms(BaseModel):
    bricks_per_m3: float
    mortar_m3_per_m3_brickwork: float
    mortar_cement_sand_ratio: list[float]
    concrete_mix_ratio: list[float]
    dry_volume_factor_mortar: float
    dry_volume_factor_concrete: float
    cement_bag_m3: float
    steel_kg_per_m3_slab: float
    lean_concrete_mix_ratio: list[float]
    steel_kg_per_m3_plinth_beam: float
    steel_kg_per_m3_lintel: float
    steel_kg_per_m3_roof_beam: float
    steel_kg_per_m3_column: float
    steel_kg_per_m3_column_footing: float


class Assumptions(BaseModel):
    """Sizes that are not on a floor plan. The user can change them, unlike the norms."""
    model_config = ConfigDict(extra="forbid")

    footing_width_external_mm: float = Field(ge=0)
    footing_width_internal_mm: float = Field(ge=0)
    footing_thickness_mm: float = Field(ge=0)
    foundation_depth_mm: float = Field(ge=0)
    foundation_wall_external_mm: float = Field(ge=0)
    foundation_wall_internal_mm: float = Field(ge=0)
    plinth_height_mm: float = Field(ge=0)
    plinth_beam_width_mm: float = Field(ge=0)
    plinth_beam_depth_mm: float = Field(ge=0)
    floor_concrete_mm: float = Field(ge=0)
    lintel_depth_mm: float = Field(ge=0)
    lintel_bearing_mm: float = Field(ge=0)
    roof_beam_width_mm: float = Field(ge=0)
    roof_beam_depth_mm: float = Field(ge=0)
    column_footing_side_mm: float = Field(ge=0)
    column_footing_thickness_mm: float = Field(ge=0)
    plaster_mm: float = Field(ge=0)
    tile_bedding_mm: float = Field(ge=0)
    skirting_height_mm: float = Field(ge=0)
    wall_finish: Literal["paint", "whitewash", "none"]
    points_per_room: float = Field(ge=0)
    wire_run_m: float = Field(ge=0)
    wires_per_point: float = Field(ge=0)
    wastage_percent: float = Field(ge=0)
    tile_wastage_percent: float = Field(ge=0)


class WallItem(BaseModel):
    label: str
    length_mm: float = Field(ge=0)
    source_text: str = ""
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None  # set by Python when merging


class OpeningItem(BaseModel):
    label: str
    count: int = Field(ge=0)
    wall: str | None = None  # tag of the wall it sits in
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None


class SlabItem(BaseModel):
    label: str
    length_mm: float | None = None
    width_mm: float | None = None
    area_m2: float | None = None
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None


class ColumnItem(BaseModel):
    label: str
    count: int = Field(ge=0)
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None


class RoomItem(BaseModel):
    name: str = ""
    confidence: float = Field(1.0, ge=0, le=1)
    sheet: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _no_name(cls, name: object) -> object:
        return "" if name is None else name


class ExtractionResult(BaseModel):
    sheet_kind: str = "floor_plan"
    floor_level: FloorLevel = "unknown"
    summary: str = ""
    scale_note: str = ""
    labels: dict[str, DetectedLabel] = {}
    walls: list[WallItem] = []
    openings: list[OpeningItem] = []
    slabs: list[SlabItem] = []
    columns: list[ColumnItem] = []
    rooms: list[RoomItem] = []
    electrical_points: int | None = Field(None, ge=0)
    warnings: list[str] = []

    @field_validator("floor_level", mode="before")
    @classmethod
    def _known_level(cls, level: object) -> object:
        """An odd word here must not cost the whole reading."""
        return level if level in get_args(FloorLevel) else "unknown"


class ReviewResult(BaseModel):
    decision: str = "kept"
    notes: list[str] = []
    reading: ExtractionResult


class PlannedModule(BaseModel):
    name: str  # not ModuleName, so that one invented name can't spoil the reply
    use: bool
    reason: str = ""


class WorkPlan(BaseModel):
    """Gemma's answer to which work a drawing needs, before the rules have checked it."""
    modules: list[PlannedModule] = []

    @model_validator(mode="before")
    @classmethod
    def _bare_list(cls, reply: object) -> object:
        """Gemma often leaves out the object around the list."""
        return {"modules": reply} if isinstance(reply, list) else reply


class ModuleChoice(BaseModel):
    """Whether a drawing's bill includes one kind of work, and who decided that."""
    name: ModuleName
    use: bool
    reason: str = ""
    chosen_by: Literal["gemma", "rule"]


class BoqItem(BaseModel):
    item: str
    unit: str
    qty: float
    rate: float
    amount: float


class WorkItem(BaseModel):
    """What one module costs, before the quantities of the whole bill are rounded."""
    module: ModuleName
    group: str
    measure: float
    unit: str
    amount: float


class Boq(BaseModel):
    items: list[BoqItem]
    works: list[WorkItem] = []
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
    work: list[ModuleChoice] = []
    floor_level: FloorLevel = "unknown"
    electrical_points: int | None = None
    image: str = ""  # id of the preview, "" if there is none
    _reading: ExtractionResult = PrivateAttr()  # for merging, never sent


class Project(BaseModel):
    extraction: ExtractionResult
    labels: Labels  # of all files together
    file_labels: dict[str, Labels] = {}  # what the page uses: the tags of each file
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
    modules: list[ModuleName] | None = None  # None: only brickwork, slab, doors and windows, without wastage
    assumptions: Assumptions | None = None
