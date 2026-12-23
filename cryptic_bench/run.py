import fcntl
import json
import re
import subprocess
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Any, TypedDict
from uuid import uuid4

from . import copy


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
    proof: dict[str, object] | None = None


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


Submit = Callable[[str, list[dict[str, str]]], Result]
Recover = Callable[[str], Result]


def run(
    root: Path,
    month: str,
    clues: tuple[Clue, ...],
    setup: Setup,
    submit: Submit,
    *,
    resume: str | None = None,
    recover: Recover | None = None,
    concurrency: int = 1,
) -> dict[str, str | float]:
    if not 1 <= concurrency <= MAX_CONCURRENCY:
        raise ValueError(copy.INVALID_CONCURRENCY)
    if not clues or len({clue.clue_id for clue in clues}) != len(clues):
        raise ValueError("Expected a nonempty set of unique clue IDs")
    setup = setup.copy()
    if resume is not None and not re.fullmatch("[0-9a-f]{32}", resume):
        raise ValueError(copy.INVALID_RESUME)
    run_id = resume or uuid4().hex
    directory = root / "runs" / run_id
    if resume is None:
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
    path = directory / "snapshot.json"
    requests = directory / "requests"
    if resume is None:
        requests.mkdir()
        save(path, snapshot)
    with path.open() as source:
        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if json.dumps(json.load(source), sort_keys=True) != json.dumps(
            snapshot, sort_keys=True
        ):
            raise ValueError(copy.INVALID_RESUME)
        history = read_history(requests, snapshot, clues)
        recover_pending(requests, clues, history, recover)
        scores = {c: r["score"] for c, r in history.items() if "score" in r}
        waiting = [c for c in clues if c.clue_id not in scores]
        scores |= submit_all(requests, snapshot, waiting, history, submit, concurrency)
        correct = sum(scores.values())
    return {
        "run_id": run_id,
        "correct": correct,
        "total": len(clues),
        "percentage": 100 * correct / len(clues),
    }


MAX_CONCURRENCY = 9


class Paused(Exception):
    pass


Record = dict[str, Any]


def proves_zero(request_id: str, event: Record | None) -> bool:
    if event is None or type(event.get("token_count")) is not int:
        return False
    return event == {
        "request_id": request_id,
        "failure": "not_generated",
        "token_count": 0,
    }


def read_history(
    requests: Path, snapshot: Record, clues: tuple[Clue, ...]
) -> dict[str, Record]:
    # Follow retry links, independent of file order and clock changes.
    chains: dict[str, dict[str | None, Record]] = {c.clue_id: {} for c in clues}
    for file in requests.iterdir():
        if file.suffix != ".json":
            continue
        record = json.loads(file.read_text())
        chain = chains[record["clue_id"]]
        previous = record.get("retry_of")
        if (
            record["request_id"] != file.stem
            or record["run_id"] != snapshot["run_id"]
            or record["model"] != snapshot["setup"]["model"]
            or previous in chain
        ):
            raise ValueError(copy.INVALID_RESUME)
        chain[previous] = record

    history = {}
    for clue_id, chain in chains.items():
        previous = None
        while chain:
            record = chain.pop(previous)
            history[clue_id] = record
            if "score" in record or "end_time" not in record:
                if chain:
                    raise ValueError(copy.INVALID_RESUME)
                break
            previous = record["request_id"]
            if (
                not proves_zero(previous, record["proof"])
                or type(record["token_count"]) is not int
                or record["generation_status"] != "not_generated"
                or record["token_count"] != 0
            ):
                raise ValueError(copy.INVALID_RESUME)
    return history


def recover_pending(
    requests: Path,
    clues: tuple[Clue, ...],
    history: dict[str, Record],
    recover: Recover | None,
) -> None:
    """Finish every request that an interruption left without an end time."""
    proven = False
    for clue in clues:
        record = history.get(clue.clue_id)
        if record is None or "end_time" in record:
            continue
        if recover is None:
            raise ValueError(copy.INVALID_LOG)
        finish(requests, record, recover(record["request_id"]), clue)
        proven |= "score" not in record
    # A proven zero-token failure can mean a GPU fault. The operator checks first.
    if proven:
        raise Paused


def submit_all(
    requests: Path,
    snapshot: Record,
    clues: list[Clue],
    history: dict[str, Record],
    submit: Submit,
    concurrency: int,
) -> dict[str, int]:
    """Send one attempt per clue, with at most `concurrency` requests in flight."""
    stop = Event()
    scores: dict[str, int] = {}

    def attempt(clue: Clue) -> None:
        if stop.is_set():
            return
        previous = history.get(clue.clue_id)
        request_id = uuid4().hex
        record: Record = {
            "request_id": request_id,
            "run_id": snapshot["run_id"],
            "model": snapshot["setup"]["model"],
            "clue_id": clue.clue_id,
            "start_time": datetime.now(UTC).isoformat(),
        }
        if previous is not None:
            record["retry_of"] = previous["request_id"]
        save(requests / f"{request_id}.json", record)
        try:
            finish(requests, record, submit(request_id, messages(clue)), clue)
        except BaseException:
            stop.set()
            raise
        if "score" not in record:
            stop.set()
            raise Paused
        scores[clue.clue_id] = record["score"]

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(attempt, clue) for clue in clues]
        try:
            wait(futures)
        except BaseException:
            # Ctrl+C: let requests in flight finish, but send no new ones.
            stop.set()
            raise
    for future in futures:
        if error := future.exception():
            raise error
    return scores


def finish(requests: Path, record: Record, result: Result, clue: Clue) -> None:
    if result.generation_status == "not_generated":
        if (
            not proves_zero(record["request_id"], result.proof)
            or type(result.token_count) is not int
            or result.token_count != 0
        ):
            raise ValueError(copy.INVALID_LOG)
        record["proof"] = result.proof
    else:
        record["score"] = score_answer(result, clue.answer)
    record.update(
        end_time=datetime.now(UTC).isoformat(),
        generation_status=result.generation_status,
        token_count=result.token_count,
        stop_reason=result.stop_reason,
        error=result.error,
        final_answer=result.final_answer,
    )
    save(requests / f"{record['request_id']}.json", record)
