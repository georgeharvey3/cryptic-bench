import json
import os
from pathlib import Path

from .run import Clue, Result, Setup, run

MONTH = "2026-11"
CLUES = (
    Clue("a1", "Frozen dessert from cream and ice (3,5)", "(3,5)", "ICE CREAM"),
    Clue("d2", "Small car made from a tin and a can", "(3-3)", "TIN-CAN"),
    Clue("a3", "Pet hidden in educate", "(3)", "CAT"),
    Clue("d4", "Coffee shop", "(4)", "CAFE"),
)

SETUP: Setup = {
    "model": "sample",
    "revision": "1",
    "engine": "scripted-v1",
    "gpu": "simulated",
    "quantization": "none",
    "reasoning_effort": 75,
    "temperature": 1.0,
    "top_p": 0.95,
    "max_tokens": 16384,
}


def main() -> None:
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    responses = iter(
        (
            Result("ICE CREAM", 3, "stop"),
            Result("TIN-CAN", 3, "stop"),
            Result("DOG", 1, "stop"),
            Result(None, 16384, "length"),
        )
    )
    summary = run(
        root / "cryptic-bench",
        MONTH,
        CLUES,
        SETUP,
        lambda request_id, messages: next(responses),
    )
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
