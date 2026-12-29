"""Merge the sheets of one project and complete every tag with standard sizes. Pure Python."""
import json

from app.config import DEFAULTS_DIR
from app.schemas import DetectedLabel, ExtractionResult, LabelDef, Labels

NEEDED_FIELDS = {
    "wall": ("material", "thickness_mm", "height_mm"),
    "door": ("width_mm", "height_mm"),
    "window": ("width_mm", "height_mm"),
    "slab": ("thickness_mm",),
    "column": ("width_mm", "thickness_mm", "height_mm"),
}


def load_standard_sizes() -> dict:
    return json.loads((DEFAULTS_DIR / "standard_sizes.json").read_text(encoding="utf-8"))


def merge_sheets(sheets: list[tuple[str, ExtractionResult]], files: list[str] | None = None) -> ExtractionResult:
    """Join all sheets. Works on copies, so cached readings never change.
    `files`: the file of each sheet, if there are several. A tag may mean something else in every file."""
    merged = ExtractionResult()
    scale_notes: list[str] = []
    described_in: dict[str, str] = {}  # the file that described a tag first
    for (name, ex), file in zip(sheets, files or [""] * len(sheets)):
        prefix = f"{name}: " if len(sheets) > 1 else ""
        for field in ("walls", "openings", "slabs", "columns", "rooms"):
            getattr(merged, field).extend(
                item.model_copy(update={"sheet": name}) for item in getattr(ex, field))
        merged.warnings.extend(prefix + w for w in ex.warnings)
        if ex.scale_note and ex.scale_note not in scale_notes:
            scale_notes.append(ex.scale_note)

        for tag, label in ex.labels.items():
            first = merged.labels.get(tag)
            if first is None:
                merged.labels[tag] = label.model_copy()
                described_in[tag] = file
                continue
            if first.type != label.type and described_in[tag] == file:
                merged.warnings.append(
                    f"{name}: {tag} is a {label.type} here but a {first.type} on an earlier sheet; "
                    f"{first.type} is used")
            # The first sheet wins; later sheets (e.g. a door schedule) fill its gaps.
            for field in DetectedLabel.model_fields:
                if not getattr(first, field):
                    setattr(first, field, getattr(label, field))
    merged.scale_note = "; ".join(scale_notes)
    return merged


def _guess_types(ex: ExtractionResult) -> dict[str, str]:
    """A type for every tag that is used on the drawing but was not described."""
    guessed: dict[str, str] = {}
    for wall in ex.walls:
        guessed.setdefault(wall.label, "wall")
    for slab in ex.slabs:
        guessed.setdefault(slab.label, "slab")
    for column in ex.columns:
        guessed.setdefault(column.label, "column")
    for opening in ex.openings:
        guessed.setdefault(opening.label, "door" if opening.label.upper().startswith("D") else "window")
    return {tag: kind for tag, kind in guessed.items() if tag not in ex.labels}


def resolve_labels(extraction: ExtractionResult, standard_sizes: dict | None = None) -> Labels:
    sizes = standard_sizes or load_standard_sizes()
    labels = {tag: LabelDef(**label.model_dump()) for tag, label in extraction.labels.items()}
    for tag, kind in _guess_types(extraction).items():
        labels[tag] = LabelDef(type=kind, assumed=["type"])

    for label in labels.values():
        if label.type == "wall" and not label.wall_kind:
            label.wall_kind = "external"
            label.assumed.append("wall_kind")
        standard = sizes[f"wall_{label.wall_kind}" if label.type == "wall" else label.type]
        for field in NEEDED_FIELDS[label.type]:
            if not getattr(label, field):
                setattr(label, field, standard[field])
                label.assumed.append(field)
    return labels
