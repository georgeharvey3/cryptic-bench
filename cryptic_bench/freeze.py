import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from . import copy
from .collect import data_root
from .collection import Collection
from .review import review


def require_source(source: str) -> None:
    link = urlsplit(source)
    if (
        link.scheme not in {"http", "https"}
        or not link.hostname
        or any(c.isspace() for c in source)
    ):
        raise ValueError(copy.INVALID_SOURCE)


NOTICES = (
    "https://www.theguardian.com/theguardian/series/corrections-and-clarifications"
)


def preview(collection: Collection) -> None:
    puzzles = {
        url: puzzle.get("instructions")
        for url, puzzle in collection.puzzles.items()
        if puzzle["result"] == "collected"
    }
    print(json.dumps({"notices": NOTICES, "puzzles": puzzles}, indent=2))


def approve(directory: Path, collection: Collection) -> None:
    saved = json.loads((directory / "review.json").read_text())
    checked = review(collection, saved["items"])
    if (
        collection.month != directory.name
        or checked != saved
        or checked["pending"]
        or not checked["clues"]
    ):
        raise ValueError(copy.REVIEW_REQUIRED)
    for item in checked["items"].values():
        for change in item["corrections"].values():
            if not change.get("sources"):
                raise ValueError(copy.INVALID_SOURCE)
            for source in change["sources"]:
                require_source(source)
    frozen = {
        "month": collection.month,
        "approved": True,
        "approved_at": datetime.now(UTC).isoformat(),
        **checked,
    }
    # Publish the complete file atomically without replacing an earlier approval.
    with NamedTemporaryFile(mode="w", dir=directory) as temp:
        json.dump(frozen, temp, indent=2)
        temp.flush()
        (directory / "frozen.json").hardlink_to(temp.name)


def record_late(directory: Path, clue_id: str, source: str, correction: str) -> None:
    frozen = json.loads((directory / "frozen.json").read_text())
    require_source(source)
    if clue_id not in frozen["items"] or not correction.strip():
        raise ValueError(copy.INVALID_CORRECTION)
    note = {
        "recorded_at": datetime.now(UTC).isoformat(),
        "clue_id": clue_id,
        "source": source,
        "correction": correction,
    }
    with (directory / "late-corrections.jsonl").open("a") as log:
        log.write(json.dumps(note) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month", required=True, metavar=copy.MONTH)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--preview", action="store_true")
    action.add_argument("--approve", action="store_true")
    action.add_argument("--late-correction", nargs=3, metavar=copy.LATE_CORRECTION)
    args = parser.parse_args()
    try:
        month = date.fromisoformat(args.month + "-01").strftime("%Y-%m")
        directory = data_root() / month
        if args.late_correction:
            record_late(directory, *args.late_correction)
            return
        collection = Collection(
            **json.loads((directory / "collection.json").read_text())
        )
        if args.preview:
            preview(collection)
        else:
            approve(directory, collection)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
