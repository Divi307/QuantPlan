"""Measure how well Gemma reads the sample drawings. Makes real API calls."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app import config, gemma_client  # noqa: E402
from app.schemas import ExtractionResult  # noqa: E402

SAMPLES_DIR = BACKEND_DIR / "samples"
REPORT = BACKEND_DIR.parent / "FEASIBILITY.md"
RESULTS = config.LOG_DIR / "feasibility_results.json"
LENGTH_TOLERANCE = 0.05
GO_SHARE = 0.8


def find_samples(only: list[str] | None) -> list[tuple[Path, dict]]:
    samples = []
    for truth_file in sorted(SAMPLES_DIR.glob("*.truth.json")):
        name = truth_file.name.removesuffix(".truth.json")
        if only and name not in only:
            continue
        image = next((p for ext in (".png", ".jpg", ".jpeg") if (p := SAMPLES_DIR / (name + ext)).exists()), None)
        if image:
            samples.append((image, json.loads(truth_file.read_text(encoding="utf-8"))))
    return samples


def score(reading: ExtractionResult, truth: dict) -> dict:
    """Compare one reading with the truth. `mistakes` is empty when the run passes."""
    mistakes = []

    lengths: dict[str, float] = defaultdict(float)
    for wall in reading.walls:
        lengths[wall.label] += wall.length_mm
    for tag in sorted(truth["wall_length_mm_per_label"].keys() | lengths.keys()):
        expected, got = truth["wall_length_mm_per_label"].get(tag, 0), lengths.get(tag, 0)
        if abs(got - expected) > LENGTH_TOLERANCE * expected:
            mistakes.append(f"{tag} length {got:g}, expected {expected:g}")

    counts: Counter[str] = Counter()
    for opening in reading.openings:
        counts[opening.label] += opening.count
    for tag in sorted(truth["opening_counts"].keys() | counts.keys()):
        if counts[tag] != truth["opening_counts"].get(tag, 0):
            mistakes.append(f"{tag} count {counts[tag]}, expected {truth['opening_counts'].get(tag, 0)}")

    for thing, got in (("rooms", len(reading.rooms)), ("columns", sum(c.count for c in reading.columns))):
        if got != truth[thing]:
            mistakes.append(f"{got} {thing}, expected {truth[thing]}")

    for tag, expected in truth["label_types"].items():
        label = reading.labels.get(tag)
        for field, value in expected.items():
            if getattr(label, field, None) != value:
                mistakes.append(f"{tag} {field} {getattr(label, field, None)}, expected {value}")

    true_walls = Counter((w["label"], round(w["length_mm"])) for w in truth["wall_segments"])
    read_walls = Counter((w.label, round(w.length_mm)) for w in reading.walls)
    true_area = sum(s["length_mm"] * s["width_mm"] for s in truth["slabs"]) / 1e6
    read_area = sum(s.length_mm * s.width_mm / 1e6 if s.length_mm and s.width_mm else s.area_m2 or 0
                    for s in reading.slabs)
    return {
        "passed": not mistakes,
        "mistakes": mistakes,
        "exact_dimensions": sum((true_walls & read_walls).values()),
        "total_dimensions": sum(true_walls.values()),
        "slab_area_error_pct": round(abs(read_area - true_area) / true_area * 100, 1) if true_area else None,
        # what two runs must share to count as agreeing
        "fingerprint": json.dumps([sorted(lengths.items()), sorted(counts.items())]),
    }


def run_once(job: tuple[Path, dict, int]) -> dict:
    image, truth, run = job
    result = {"sample": image.stem, "kind": truth["kind"], "run": run, "error": ""}
    try:
        reading, seconds = gemma_client.timed_extract(image.read_bytes())
        result |= {"seconds": round(seconds, 1)} | score(reading, truth)
    except Exception as e:  # record it and carry on with the other samples
        result |= {"error": f"{type(e).__name__}: {str(e)[:300]}", "passed": False}
    print(f"{image.stem} run {run}: "
          + (f"ERROR {result['error']}" if result["error"] else
             f"{'pass' if result['passed'] else 'FAIL ' + '; '.join(result['mistakes'])} ({result['seconds']} s)"),
          flush=True)
    return result


def verdict_of(results: list[dict]) -> str:
    """GO / NO-GO from the first run of each clean (cad) sample."""
    first = [r for r in results if r["kind"] == "cad" and r["run"] == 1]
    if not first:
        return "ERROR: no clean (cad) sample was run, so there is no verdict"
    if any(r["error"] for r in first):
        return "ERROR: some calls failed, so there is no verdict"
    passed = sum(r["passed"] for r in first)
    share = passed / len(first)
    return f"{'GO' if share >= GO_SHARE else 'NO-GO'}: {passed} of {len(first)} clean samples passed ({share:.0%})"


def runs_agree(results: list[dict], sample: str) -> str:
    prints = [r["fingerprint"] for r in results if r["sample"] == sample and not r["error"]]
    return "n/a" if len(prints) < 2 else "yes" if len(set(prints)) == 1 else "no"


def write_report(results: list[dict], verdict: str) -> None:
    lines = [
        "# Can Gemma read the drawings?", "",
        f"**{verdict}**", "",
        f"Model: `{config.GEMMA_MODEL}`. A run passes when each wall tag's total length is within "
        f"{LENGTH_TOLERANCE:.0%}, every door and window count is exact, every tag type is right, and the rooms and columns are counted right.", "",
        "| Sample | Kind | Run | Result | Exact dimensions | Slab area error | Time | Runs agree | Notes |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if r["error"]:
            cells = ["ERROR", "", "", "", "", r["error"].replace("|", "/").replace("\n", " ")]
        else:
            area = r["slab_area_error_pct"]
            cells = ["pass" if r["passed"] else "FAIL", f"{r['exact_dimensions']}/{r['total_dimensions']}",
                     "n/a" if area is None else f"{area}%", f"{r['seconds']} s",
                     runs_agree(results, r["sample"]), "; ".join(r["mistakes"])]
        lines.append("| " + " | ".join([r["sample"], r["kind"], str(r["run"]), *cells]) + " |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps({"verdict": verdict, "results": results}, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=2, help="readings per sample (default 2)")
    parser.add_argument("--only", nargs="+", metavar="NAME", help="only these samples, e.g. plan_v1")
    parser.add_argument("--parallel", type=int, default=4, help="calls at the same time (default 4)")
    args = parser.parse_args()

    samples = find_samples(args.only)
    if not samples:
        parser.error("no matching samples; run scripts/make_samples.py first")
    jobs = [(image, truth, run) for run in range(1, args.runs + 1) for image, truth in samples]
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        results = list(pool.map(run_once, jobs))
    results.sort(key=lambda r: (r["sample"], r["run"]))

    verdict = verdict_of(results)
    write_report(results, verdict)
    print(f"\n{verdict}\nReport: {REPORT}")


if __name__ == "__main__":
    main()
