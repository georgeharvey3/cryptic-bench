import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

from . import copy
from .collection import collect
from .guardian import LONDON


def download(url: str) -> str:
    with urlopen(url, timeout=30) as response:
        body: bytes = response.read()
        return body.decode("utf-8")


def data_root() -> Path:
    return (
        Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        / "cryptic-bench"
    )


def main() -> int:
    root = data_root()
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--month", metavar=copy.MONTH)
    parser.add_argument(
        "--import-page", metavar=copy.PAGE, nargs=2, action="append", default=[]
    )
    parser.add_argument(
        "--no-puzzle", metavar=copy.DECISION, nargs=2, action="append", default=[]
    )
    parser.add_argument(
        "--checked-page", metavar=copy.PAGE, nargs=2, action="append", default=[]
    )
    args = parser.parse_args()
    try:
        result = collect(
            root,
            now=datetime.now(LONDON),
            fetch=None if args.offline else download,
            resume=args.month,
            saved_pages={url: Path(path).read_text() for url, path in args.import_page},
            checked_pages={
                url: Path(path).read_text() for url, path in args.checked_page
            },
            no_puzzle=dict(args.no_puzzle),
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "month": result.month,
                "ready_for_review": result.ready_for_review,
                "gaps": result.gaps,
            }
        )
    )
    return 0 if result.ready_for_review else 1


if __name__ == "__main__":
    raise SystemExit(main())
