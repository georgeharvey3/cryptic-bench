import argparse
import json
import re
from pathlib import Path

from . import copy
from .run import SYSTEM, Clue, messages


def result(directory: Path, snapshot: dict) -> str:
    model = snapshot["setup"]["model"]
    ids = {clue["clue_id"] for clue in snapshot["clues"]}
    if not ids or len(ids) != len(snapshot["clues"]):
        raise ValueError(copy.INVALID_REPORT_SET)
    scores: dict[str, int] = {}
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
        if clue in scores or type(score) is not int or score not in (0, 1):
            raise ValueError(copy.INVALID_SCORE)
        scores[clue] = score
    if len(scores) == len(ids):
        return copy.complete(model, sum(scores.values()), len(ids))
    return copy.progress(model, len(scores), len(ids))


def validate_settings(setup: dict) -> None:
    for field in ("model", "revision", "quantization"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/+(): -]*", setup[field]):
            raise ValueError(copy.INVALID_SETTINGS)
    for field in ("reasoning_effort", "max_tokens", "temperature", "top_p"):
        if type(setup[field]) not in (int, float):
            raise ValueError(copy.INVALID_SETTINGS)


def publish(root: Path, runs: list[Path]) -> Path:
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
        )
    )
    if link not in original:
        readme.write_text(original.replace(copy.MARKER, copy.MARKER + "\n" + link))
    return page


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", metavar=copy.RUN, type=Path, nargs="+")
    args = parser.parse_args()
    print(publish(Path.cwd(), args.runs))


if __name__ == "__main__":
    main()
