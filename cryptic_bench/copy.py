MONTH = "YYYY-MM"
PAGE = ("URL", "FILE")
DECISION = ("DATE", "REASON")

INVALID_SET = "Invalid frozen set"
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
