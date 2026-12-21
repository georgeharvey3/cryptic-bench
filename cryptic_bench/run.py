import json
import re
import subprocess
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict
from uuid import uuid4


class Setup(TypedDict):
    model: str
    revision: str
    engine: str
    gpu: str
    quantization: str
    reasoning_effort: int
    temperature: float
    top_p: float
    max_tokens: int


@dataclass(frozen=True)
class Clue:
    clue_id: str
    text: str
    lengths: str
    answer: str


@dataclass(frozen=True)
class Result:
    final_answer: str | None
    token_count: int | None
    stop_reason: str
    generation_status: str = "generated"
    error: str | None = None


SYSTEM = (
    "Solve the British cryptic crossword clue. The numbers in parentheses give "
    "the answer lengths. Commas separate words. Hyphens indicate hyphenated words. "
    "Return your best guess on one line, even if unsure. Use letters only. "
    "Omit spaces, hyphens, and punctuation. Give no explanation, label, or alternative answer."
)


def messages(clue: Clue) -> list[dict[str, str]]:
    text = clue.text.rstrip().removesuffix(clue.lengths).rstrip()
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"{text} {clue.lengths}"},
    ]


def letters(answer: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", answer) if c.isalpha()
    ).casefold()


def score_answer(result: Result, key: str) -> int:
    if result.error or result.stop_reason in {"refusal", "error"}:
        return 0
    answer = letters(result.final_answer or "")
    return int(bool(answer) and answer == letters(key))


def save(path: Path, record: dict[str, object]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, indent=2))
    temporary.replace(path)


def load_frozen(path: Path) -> tuple[str, tuple[Clue, ...]]:
    frozen = json.loads(path.read_text())
    month = frozen["month"]
    clues = tuple(Clue(**entry) for entry in frozen["clues"])
    if (
        frozen["approved"] is not True
        or not re.fullmatch(r"\d{4}-(0[1-9]|1[012])", month)
        or not clues
        or len({c.clue_id for c in clues}) != len(clues)
        or not all(
            isinstance(v, str) and v.strip() for c in clues for v in vars(c).values()
        )
    ):
        raise ValueError
    return month, clues


def run(
    root: Path,
    month: str,
    clues: tuple[Clue, ...],
    setup: Setup,
    submit: Callable[[str, list[dict[str, str]]], Result],
) -> dict[str, str | float]:
    if not clues or len({clue.clue_id for clue in clues}) != len(clues):
        raise ValueError("Expected a nonempty set of unique clue IDs")
    setup = setup.copy()
    run_id = uuid4().hex
    directory = root / "runs" / run_id
    directory.mkdir(mode=0o700, parents=True)
    snapshot: dict[str, object] = {
        "run_id": run_id,
        "month": month,
        "clues": [{**asdict(clue), "messages": messages(clue)} for clue in clues],
        "setup": setup,
        "code_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip(),
    }
    save(directory / "snapshot.json", snapshot)
    requests = directory / "requests"
    requests.mkdir()
    correct = 0
    for clue in clues:
        request_id = uuid4().hex
        path = requests / f"{request_id}.json"
        record: dict[str, object] = {
            "request_id": request_id,
            "run_id": run_id,
            "model": setup["model"],
            "clue_id": clue.clue_id,
            "start_time": datetime.now(UTC).isoformat(),
        }
        save(path, record)
        result = submit(request_id, messages(clue))
        score = score_answer(result, clue.answer)
        record.update(
            end_time=datetime.now(UTC).isoformat(),
            generation_status=result.generation_status,
            token_count=result.token_count,
            stop_reason=result.stop_reason,
            error=result.error,
            final_answer=result.final_answer,
            score=score,
        )
        save(path, record)
        correct += score
    return {
        "run_id": run_id,
        "correct": correct,
        "total": len(clues),
        "percentage": 100 * correct / len(clues),
    }
