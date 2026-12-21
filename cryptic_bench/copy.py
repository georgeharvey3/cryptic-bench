MONTH = "YYYY-MM"
PAGE = ("URL", "FILE")
DECISION = ("DATE", "REASON")

FROZEN = "FROZEN"
SETUP = "SETUP"
INVALID_SETUP = "Verify the DeepSeek setup"
INVALID_SET = "Use an approved frozen set"
INVALID_ENDPOINT = "Set OPENAI_COMPATIBLE_API_BASE and OPENAI_COMPATIBLE_API_KEY"
INTERRUPTED = "Review the last request in the GPU logs"
LOCAL_ERROR = "Verify Git access and private storage"
API_USAGE = "Omit SETUP with --api-only"

INVALID_REPORT_SET = "Invalid frozen set"
INVALID_REQUEST = "Unmatched request"
INVALID_SCORE = "Invalid or duplicate score"


def progress(model: str, scored: int, total: int) -> str:
    return f"| {model} | Incomplete · {scored}/{total} scored |"


def complete(model: str, correct: int, total: int) -> str:
    return f"| {model} | {correct}/{total} correct · {100 * correct / total:.1f}% |"


MARKER = "<!-- monthly reports -->"
INVALID_INDEX = "Missing or duplicate report marker"
INVALID_SETTINGS = "Invalid model settings"


def report_link(month: str) -> str:
    return f"- [{month}](reports/{month}.md)"


def settings(setup: dict) -> str:
    return (
        f"### {setup['model']}\n\n"
        f"- Revision: `{setup['revision']}`\n"
        f"- Quantization: `{setup['quantization']}`\n"
        f"- Reasoning effort: {setup['reasoning_effort']}/100\n"
        f"- Token limit: {setup['max_tokens']}\n"
        f"- Temperature: {setup['temperature']}\n"
        f"- `top_p`: {setup['top_p']}"
    )


RUN = "RUN_DIRECTORY"

REVIEW_REQUIRED = "Repeat clue review"
INVALID_SOURCE = "Enter correction URL"
LATE_CORRECTION = ("CLUE_ID", "URL", "CORRECTION")
INVALID_CORRECTION = "Check clue and correction"

INVALID_RESUME = "Check run ID, snapshot and request history"
INVALID_LOG = "Check GPU log for the pending request"
PAUSED = "Run paused after repeated zero-token failures"

CALIBRATION_SAMPLE = "Fewer than 100 blogged clues for labeller calibration"
LABELLER_FAILED = "Claude labeller failed"

TECHNIQUES = "TECHNIQUES_JSON"
INVALID_TECHNIQUES = "Review techniques for the frozen set"
NO_VALUE = "—"


def technique_header(models: list[str]) -> str:
    return (
        "| Technique | Clues | "
        + " | ".join(models)
        + " |\n| --- | --- |"
        + " --- |" * len(models)
    )


def technique_row(name: str, clues: int, cells: list[str]) -> str:
    return f"| {name} | {clues} | " + " | ".join(cells) + " |"


def accuracy(share: float, low: float, high: float) -> str:
    return f"{100 * share:.1f}% ({100 * low:.1f}–{100 * high:.1f})"


def techniques_section(table: str) -> str:
    return (
        "## Techniques\n\n"
        "Each clue has one or more techniques. Code checks, the Fifteensquared blog "
        "and a language model from an unscored family assign them. "
        "The operator reviews disagreements.\n"
        "Each cell gives the accuracy and its 95% Wilson interval. "
        "Incomplete runs show —.\n\n" + table + "\n\n"
    )
