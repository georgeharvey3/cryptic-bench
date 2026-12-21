import argparse
import json
import math
import re
from pathlib import Path

from . import copy
from .run import SYSTEM, Clue, messages, save
from .techniques import TAXONOMY


def scores(directory: Path, snapshot: dict) -> dict[str, int]:
    model = snapshot["setup"]["model"]
    ids = {clue["clue_id"] for clue in snapshot["clues"]}
    if not ids or len(ids) != len(snapshot["clues"]):
        raise ValueError(copy.INVALID_REPORT_SET)
    found: dict[str, int] = {}
    for path in (directory / "requests").glob("*.json"):
        record = json.loads(path.read_text())
        clue = record["clue_id"]
        if (
            record["run_id"] != snapshot["run_id"]
            or record["model"] != model
            or clue not in ids
        ):
            raise ValueError(copy.INVALID_REQUEST)
        score = record.get("score")
        if score is None:
            continue
        if clue in found or type(score) is not int or score not in (0, 1):
            raise ValueError(copy.INVALID_SCORE)
        found[clue] = score
    return found


def result(directory: Path, snapshot: dict) -> str:
    model = snapshot["setup"]["model"]
    found, total = scores(directory, snapshot), len(snapshot["clues"])
    if len(found) == total:
        return copy.complete(model, sum(found.values()), total)
    return copy.progress(model, len(found), total)


def family(model: str) -> str:
    return re.split(r"[-_\s/]", model.strip(), maxsplit=1)[0].casefold()


def wilson(correct: int, total: int, z: float = 1.96) -> tuple[float, float]:
    share = correct / total
    centre = share + z * z / (2 * total)
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return (centre - spread) / scale, (centre + spread) / scale


def solve(matrix: list[list[float]], vector: list[float]) -> list[float]:
    size = len(vector)
    rows = [row[:] + [value] for row, value in zip(matrix, vector)]
    for col in range(size):
        pivot = max(range(col, size), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(size):
            if r != col:
                factor = rows[r][col] / rows[col][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
    return [rows[r][size] / rows[r][r] for r in range(size)]


def logistic(
    features: list[list[float]], outcomes: list[int], penalty: float = 1.0
) -> list[float]:
    """Fit a ridge logistic regression by Newton steps. Index 0 is the intercept."""
    width = len(features[0])
    weights = [0.0] * width
    for _ in range(50):
        gradient = [-penalty * w if j else 0.0 for j, w in enumerate(weights)]
        hessian = [
            [penalty if i == j and i else 0.0 for j in range(width)]
            for i in range(width)
        ]
        for row, outcome in zip(features, outcomes):
            chance = 1 / (1 + math.exp(-sum(w * x for w, x in zip(weights, row))))
            for i in range(width):
                gradient[i] += (outcome - chance) * row[i]
                for j in range(width):
                    hessian[i][j] += chance * (1 - chance) * row[i] * row[j]
        step = solve(hessian, gradient)
        weights = [w + s for w, s in zip(weights, step)]
        if max(abs(s) for s in step) < 1e-9:
            break
    return weights


def technique_table(
    path: Path, runs: dict[str, dict[str, int] | None], ids: set[str]
) -> str:
    data = json.loads(path.read_text())
    items = data["items"]
    labeller = data.get("labeller")
    if (
        items.keys() != ids
        or data["pending"]
        or data["flagged"]
        or (labeller and family(labeller) in {family(m) for m in runs})
    ):
        raise ValueError(copy.INVALID_TECHNIQUES)
    lists = {clue: set(item["techniques"]) for clue, item in items.items()}
    if not all(names and names <= set(TAXONOMY) for names in lists.values()):
        raise ValueError(copy.INVALID_TECHNIQUES)
    lines = [copy.technique_header(list(runs))]
    for name in TAXONOMY:
        clues = [clue for clue, names in lists.items() if name in names]
        cells = []
        for found in runs.values():
            if found is None or not clues:
                cells.append(copy.NO_VALUE)
            else:
                correct = sum(found[clue] for clue in clues)
                cells.append(
                    copy.accuracy(correct / len(clues), *wilson(correct, len(clues)))
                )
        lines.append(copy.technique_row(name, len(clues), cells))

    used = [name for name in TAXONOMY if any(name in v for v in lists.values())]
    fits: dict[str, object] = {}
    for model, found in runs.items():
        if found is None:
            continue
        order = sorted(found)
        weights = logistic(
            [[1.0] + [float(n in lists[c]) for n in used] for c in order],
            [found[c] for c in order],
        )
        fits[model] = {
            "penalty": 1.0,
            "intercept": weights[0],
            "coefficients": dict(zip(used, weights[1:])),
        }
    save(path.parent / "regression.json", fits)
    return copy.techniques_section("\n".join(lines))


def validate_settings(setup: dict) -> None:
    for field in ("model", "revision", "quantization"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/+(): -]*", setup[field]):
            raise ValueError(copy.INVALID_SETTINGS)
    for field in ("reasoning_effort", "max_tokens", "temperature", "top_p"):
        if type(setup[field]) not in (int, float):
            raise ValueError(copy.INVALID_SETTINGS)


def publish(root: Path, runs: list[Path], techniques: Path | None = None) -> Path:
    snapshots = [json.loads((run / "snapshot.json").read_text()) for run in runs]
    first = snapshots[0]
    month = first["month"]
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ValueError(copy.MONTH)
    for item in first["clues"]:
        clue = Clue(item["clue_id"], item["text"], item["lengths"], item["answer"])
        if item["messages"] != messages(clue):
            raise ValueError(copy.INVALID_REPORT_SET)
    rows = {}
    complete: dict[str, dict[str, int] | None] = {}
    for run, snapshot in zip(runs, snapshots):
        setup = snapshot["setup"]
        validate_settings(setup)
        model = setup["model"]
        if (
            snapshot["month"] != month
            or snapshot["clues"] != first["clues"]
            or model in rows
        ):
            raise ValueError(copy.INVALID_REPORT_SET)
        rows[model] = result(run, snapshot)
        found = scores(run, snapshot)
        complete[model] = found if len(found) == len(snapshot["clues"]) else None
    section = ""
    if techniques is not None:
        ids = {clue["clue_id"] for clue in first["clues"]}
        section = technique_table(techniques, complete, ids)
    page = root / "reports" / f"{month}.md"
    readme = root / "README.md"
    original = readme.read_text()
    link = copy.report_link(month)
    if original.count(copy.MARKER) != 1:
        raise ValueError(copy.INVALID_INDEX)
    page.parent.mkdir(exist_ok=True)
    template = Path(__file__).with_suffix(".md").read_text()
    page.write_text(
        template.format(
            month=month,
            rows="\n".join(rows.values()),
            system=SYSTEM,
            settings="\n\n".join(copy.settings(s["setup"]) for s in snapshots),
            techniques=section,
        )
    )
    if link not in original:
        readme.write_text(original.replace(copy.MARKER, copy.MARKER + "\n" + link))
    return page


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", metavar=copy.RUN, type=Path, nargs="+")
    parser.add_argument("--techniques", type=Path, metavar=copy.TECHNIQUES)
    args = parser.parse_args()
    print(publish(Path.cwd(), args.runs, args.techniques))


if __name__ == "__main__":
    main()
