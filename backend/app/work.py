"""Check Gemma's choice of work modules against what was read. Pure Python."""
from app.modules import ALL_MODULES
from app.schemas import ExtractionResult, ModuleChoice, ModuleName, WorkPlan

# What a module needs. Without it there is nothing to calculate.
NEEDS: dict[ModuleName, tuple[str, ...]] = {
    "brickwork": ("walls",),
    "slab": ("slabs",),
    "doors_windows": ("openings",),
    "column": ("columns",),
    "foundation": ("walls",),
    "plinth_beam": ("walls",),
    "ground_floor": ("walls", "slabs"),
    "lintel": ("openings",),
    "roof_beam": ("walls", "slabs"),
    "plaster": ("walls",),
    "floor_tiles": ("walls", "slabs"),
    "wall_finish": ("walls",),
    "wiring": ("walls",),
}
NAMES = {"walls": "walls", "slabs": "slab", "openings": "doors or windows", "columns": "columns"}
ALWAYS = ("brickwork", "slab", "doors_windows", "column", "lintel")
ON_THE_GROUND = ("foundation", "plinth_beam", "ground_floor")


def _missing(reading: ExtractionResult, module: ModuleName) -> str:
    """The first thing the module needs that was not read; empty if it has everything."""
    there = {
        "walls": bool(reading.walls),
        "slabs": bool(reading.slabs),
        "openings": any(o.count for o in reading.openings),
        "columns": any(c.count for c in reading.columns),
    }
    return next((NAMES[need] for need in NEEDS[module] if not there[need]), "")


def is_building(reading: ExtractionResult) -> bool:
    """False for schedules, elevations and other sheets without anything to build."""
    return any(not _missing(reading, module) for module in ALL_MODULES)


def _rule(reading: ExtractionResult, module: ModuleName) -> tuple[bool | None, str]:
    """What the rules demand and why. None: Gemma may decide."""
    if missing := _missing(reading, module):
        verb = "was" if missing == "slab" else "were"
        return False, f"no {missing} {verb} read"
    if module in ALWAYS:
        return True, "what it is made of was read from the drawing"
    if module in ON_THE_GROUND and reading.floor_level == "upper":
        return False, "the drawing is of an upper floor"
    if module in ON_THE_GROUND and reading.floor_level == "ground":
        return True, "the drawing is of the ground floor"
    return None, "nothing on the drawing speaks against it"


def verify(reading: ExtractionResult, plan: WorkPlan | None) -> list[ModuleChoice]:
    """All modules, as Gemma chose them, except where a rule knows better. Without a plan, the rules choose."""
    asked = {m.name: m for m in reversed(plan.modules if plan else [])}  # the first of two answers counts
    choices = []
    for module in ALL_MODULES:
        demanded, why = _rule(reading, module)
        gemma = asked.get(module)
        if gemma and demanded in (None, gemma.use):
            choices.append(ModuleChoice(name=module, use=gemma.use, reason=gemma.reason, chosen_by="gemma"))
            continue
        if gemma:
            reason = f"Gemma {'chose this' if gemma.use else 'left this out'}, but {why}."
        else:
            reason = f"{why[0].upper()}{why[1:]}."
        choices.append(ModuleChoice(name=module, use=demanded is not False, reason=reason, chosen_by="rule"))
    return choices


def describe(choices: list[ModuleChoice], planned: bool) -> str:
    """One line for the drawing's steps. A rule's choice is never called Gemma's."""
    def listed(some: list[ModuleChoice]) -> str:
        return ", ".join(f"{c.name.replace('_', ' ')} ({c.reason.rstrip('.') or 'no reason given'})" for c in some)

    on = [c for c in choices if c.use]
    left_out = [c for c in choices if not c.use]
    if planned:
        added = [c for c in on if c.chosen_by == "rule"]
        text = f"Plan: Gemma chose {len(on) - len(added)} of {len(choices)} modules."
        if added:
            text += f" Added by the rules: {listed(added)}."
    else:
        text = f"Plan: Gemma had no time, so the standard rules chose {len(on)} modules."
    return text + (f" Left out: {listed(left_out)}." if left_out else "")
