import argparse
import json
import re
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from . import copy
from .collect import data_root
from .run import Clue, letters, load_frozen, save

TAXONOMY = (
    "anagram",
    "charade",
    "container",
    "deletion",
    "reversal",
    "hidden word",
    "homophone",
    "initial letters",
    "alternate letters",
    "double definition",
    "cryptic definition",
    "&lit",
    "spoonerism",
    "other",
)


def _words(text: str) -> list[str]:
    return [w for w in (letters(word) for word in re.split(r"[\s-]+", text)) if w]


def _runs(words: list[str]) -> list[list[str]]:
    return [words[i:j] for i in range(len(words)) for j in range(i + 1, len(words) + 1)]


def code_checks(text: str, answer: str) -> set[str]:
    """Assign the techniques that letter patterns in the clue prove."""
    target = letters(answer)
    words = _words(text)
    if len(target) < 3 or target in words:
        return set()
    joined = "".join(words)
    found = set()
    if target in joined:
        found.add("hidden word")
    elif target[::-1] in joined:
        found |= {"hidden word", "reversal"}
    runs = ["".join(run) for run in _runs(words)]
    if any(run != target and sorted(run) == sorted(target) for run in runs):
        found.add("anagram")
    if any("".join(w[0] for w in run) == target for run in _runs(words)):
        found.add("initial letters")
    if any(joined[i::2][: len(target)] == target for i in range(len(joined))):
        found.add("alternate letters")
    return found


KEYWORDS = {
    "anagram": r"\banag|\*",
    "charade": r"\+|\bfollowed by\b",
    "container": r"\bcontain|\binside\b|\baround\b|\bwithin\b|\binsert|\bembrac"
    r"|\benclos|\bswallow|\boutside\b|\bholding\b|\badmitting\b|\binvolving\b"
    r"|\bcarrying\b|\bclutching\b|\bstopped by\b|\bin (\w+ )?middle\b",
    "deletion": r"\bminus\b|\bwithout\b|\bless\b|\bdrop|\bdelet|\bremov|\bmissing\b"
    r"|\bomit|\bheadless\b|\bendless\b|\bheartless\b|\bbeheaded\b|\bcurtail",
    "reversal": r"\brevers|\bbackwards?\b|\bupside\b|<",
    "hidden word": r"(?<![\w-])hidden\b|\bconcealed\b|\blurking\b",
    "homophone": r"\bhomophone|\bsounds? like\b|\bsound of\b|\bheard\b|\baural",
    "initial letters": r"\binitial letters\b|\b(first|1st) letters\b|\binitials\b"
    r"|\bacrostic",
    "alternate letters": r"\balternate letters\b|\b(odd|even) letters\b"
    r"|\bevery other\b|\bregular letters\b|\bregularly\b|\boddly\b|\bevenly\b",
    "double definition": r"\bdouble def|(?-i:\bDD\b)|\btwo definitions\b|\btwo meanings\b",
    "cryptic definition": r"\bcryptic def|(?-i:\bCD\b)|\bcryptically defined\b",
    "&lit": r"&\s?lit\b|\band lit\b|\ball[- ]in[- ]one\b",
    "spoonerism": r"\bspooner",
}


def techniques_in(explanation: str) -> set[str]:
    """Map the words of a blog parse to techniques."""
    return {
        name
        for name, pattern in KEYWORDS.items()
        if re.search(pattern, explanation, re.IGNORECASE)
    }


BLOCKS = {"p", "tr", "li", "div", "table", "h1", "h2", "h3", "h4", "blockquote"}


class Post(HTMLParser):
    """Split a blog post into blocks of lines. A table row is one line."""

    def __init__(self, page: str):
        super().__init__(convert_charrefs=True)
        self.blocks: list[list[str]] = [[""]]
        self.continued: list[bool] = [False]
        self.cells: list[str] | None = None
        self.feed(page)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"tr", "table"} or (tag in BLOCKS and self.cells is None):
            self.blocks.append([""])
            self.continued.append(False)
            self.cells = [] if tag == "tr" else None
        elif tag in BLOCKS or tag == "br":
            self.blocks[-1].append("")
        elif tag in {"td", "th"} and self.cells is not None:
            self.cells.append("")
            self.blocks[-1][-1] += " "

    def handle_endtag(self, tag: str) -> None:
        if tag == "tr" and self.cells is not None:
            # A row with an empty number cell continues the row above.
            self.continued[-1] = len(self.cells) > 1 and not self.cells[0].strip()
            self.cells = None

    def handle_data(self, data: str) -> None:
        self.blocks[-1][-1] += data
        if self.cells:
            self.cells[-1] += data


def _answer_line(answer: str) -> re.Pattern[str]:
    spelled = r"[\s'’-]*".join(re.escape(c) for c in letters(answer).upper())
    return re.compile(r"^\W*(?:\d+[a-z]?\W+)?" + spelled + r"(?![A-Z])")


def parse_post(page: str, clues: list[Clue]) -> dict[str, set[str]]:
    """Map the parse of each blogged clue to techniques. Skip unmatched clues."""
    post = Post(page)
    post.blocks = [[" ".join(line.split()) for line in block] for block in post.blocks]
    found: dict[str, set[str]] = {}
    for clue in clues:
        pattern = _answer_line(clue.answer)
        for index, block in enumerate(post.blocks):
            start = next((i for i, x in enumerate(block) if pattern.match(x)), None)
            if start is None:
                continue
            text = block[start:]
            for later, more in zip(
                post.continued[index + 1 :], post.blocks[index + 1 :]
            ):
                if not later:
                    break
                text += more
            explanation = " ".join(text)
            # Blogs copy the clue beside the parse. Its words are not the parse.
            surface = r"\W*".join(map(re.escape, re.findall(r"\w+", clue.text)))
            explanation = re.sub(surface, " ", explanation, flags=re.IGNORECASE)
            if techniques := techniques_in(explanation):
                found[clue.clue_id] = techniques
            break
    return found


AGENT = "cryptic-bench"
SITE = "https://www.fifteensquared.net"
ROBOTS_URL = SITE + "/robots.txt"
SAMPLE = 100
MIN_DELAY = 20
# Code checks find every full hidden word, initial-letter or alternate-letter answer.
EXHAUSTIVE = {"hidden word", "initial letters", "alternate letters"}


def search_url(number: str) -> str:
    return f"{SITE}/wp-json/wp/v2/posts?search={number}&_fields=link,title,content"


class Labeller(Protocol):
    model: str

    def __call__(self, clue: Clue) -> set[str]: ...


class Blog:
    """Read Fifteensquared posts politely and keep each answer privately."""

    def __init__(self, folder: Path, fetch: Callable[[str], str], wait: Callable):
        self.folder = folder
        self.fetch = fetch
        self.wait = wait
        self.robots: RobotFileParser | None = None
        self.requests = 0

    def get(self, url: str) -> str:
        if self.requests and self.robots:
            self.wait(max(float(self.robots.crawl_delay(AGENT) or 0), MIN_DELAY))
        self.requests += 1
        return self.fetch(url)

    def post(self, number: str) -> str | None:
        path = self.folder / f"{number}.json"
        if path.exists():
            return json.loads(path.read_text())["content"]
        url = search_url(number)
        if self.robots is None:
            self.robots = RobotFileParser()
            self.robots.parse(self.get(ROBOTS_URL).splitlines())
        if not self.robots.can_fetch(AGENT, url):
            return None
        # Titles vary: "Guardian Cryptic 30127", "Guardian Cryptic crossword No 30,173".
        title = re.compile(
            rf"^(?!.*\bprize\b).*\bguardian\b.*\b{number[:-3]},?{number[-3:]}\b",
            re.IGNORECASE,
        )
        for post in json.loads(self.get(url)):
            if title.search(unescape(post["title"]["rendered"])):
                content: str = post["content"]["rendered"]
                self.folder.mkdir(mode=0o700, exist_ok=True)
                save(path, {"search": url, "post": post["link"], "content": content})
                return content
        # Search again on the next run: the blog can post later.
        return None


def puzzle_number(clue: Clue) -> str:
    return clue.clue_id.split("#")[0].rstrip("/").rsplit("/", 1)[-1]


def disagree(code: set[str], other: set[str]) -> bool:
    return bool(code - other or (other & EXHAUSTIVE) - code)


def calibrate(
    path: Path, labeller: Labeller, clues: list[Clue], blogged: dict[str, set[str]]
) -> None:
    records = json.loads(path.read_text()) if path.exists() else {}
    if labeller.model in records:
        return
    sample = [clue for clue in clues if clue.clue_id in blogged][:SAMPLE]
    if len(sample) < SAMPLE:
        raise ValueError(copy.CALIBRATION_SAMPLE)
    labels = {clue.clue_id: labeller(clue) for clue in sample}
    records[labeller.model] = {
        "recorded_at": datetime.now(UTC).isoformat(),
        "clues": [clue.clue_id for clue in sample],
        "agreement": {
            name: sum(
                (name in labels[c.clue_id]) == (name in blogged[c.clue_id])
                for c in sample
            )
            / SAMPLE
            for name in TAXONOMY
        },
    }
    save(path, records)


def assign_month(
    directory: Path,
    fetch: Callable[[str], str],
    labeller: Labeller | None,
    *,
    wait: Callable = time.sleep,
) -> dict[str, int]:
    _, frozen = load_frozen(directory / "frozen.json")
    clues = list(frozen)
    path = directory / "techniques.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    old = previous.get("items", {})
    model = labeller.model if labeller else previous.get("labeller")

    blog = Blog(directory / "fifteensquared", fetch, wait)
    blogged: dict[str, set[str]] = {}
    by_puzzle: dict[str, list[Clue]] = {}
    for clue in clues:
        by_puzzle.setdefault(puzzle_number(clue), []).append(clue)
    for number, group in by_puzzle.items():
        if page := blog.post(number):
            blogged |= parse_post(page, group)

    def cached(clue: Clue) -> list[str] | None:
        sources = old.get(clue.clue_id, {}).get("sources", {})
        return sources.get("labeller") if previous.get("labeller") == model else None

    needed = [c for c in clues if c.clue_id not in blogged and cached(c) is None]
    if labeller and needed:
        calibrate(
            directory.parent / "labeller-calibration.json", labeller, clues, blogged
        )

    items: dict[str, dict] = {}
    try:
        for clue in clues:
            sources = {}
            if code := code_checks(clue.text, clue.answer):
                sources["code"] = sorted(code)
            if clue.clue_id in blogged:
                sources["fifteensquared"] = sorted(blogged[clue.clue_id])
            elif (labels := cached(clue)) is not None:
                sources["labeller"] = labels
            elif labeller:
                sources["labeller"] = sorted(labeller(clue) & set(TAXONOMY))
            items[clue.clue_id] = item(clue, sources, old.get(clue.clue_id, {}))
    finally:
        # Keep earlier work for the clues that a labeller failure left unvisited.
        items |= {
            c.clue_id: old[c.clue_id]
            for c in clues
            if c.clue_id not in items and c.clue_id in old
        }
        pending = [k for k, v in items.items() if not v["sources"].keys() - {"code"}]
        flagged = [k for k, v in items.items() if v["flagged"]]
        save(
            path,
            {
                "month": directory.name,
                "labeller": model,
                "items": items,
                "pending": pending,
                "flagged": flagged,
            },
        )
    return {"clues": len(items), "pending": len(pending), "flagged": len(flagged)}


def item(clue: Clue, sources: dict[str, list[str]], old: dict) -> dict:
    override = old.get("override") if old.get("sources") == sources else None
    code = set(sources.get("code", []))
    others = [set(v) for k, v in sources.items() if k != "code"]
    techniques: dict[str, list[str]] = {}
    if override is not None:
        techniques = {name: ["operator"] for name in override}
    else:
        for source, names in sources.items():
            for name in names:
                techniques.setdefault(name, []).append(source)
    return {
        "text": clue.text,
        "answer": clue.answer,
        "sources": sources,
        "override": override,
        "flagged": override is None and any(disagree(code, o) for o in others),
        "techniques": dict(sorted(techniques.items())),
    }


LABEL = (
    "You classify the wordplay of a British cryptic crossword clue. "
    "You receive the clue, its lengths and its correct answer. "
    "Return every technique that the clue uses, from the given list. "
    "Use other only for a technique that is not in the list."
)


class ClaudeLabeller:
    """Ask Claude Code, signed in with the operator's subscription, for labels."""

    def __init__(self, model: str):
        self.model = model
        self.schema = json.dumps(
            {
                "type": "object",
                "properties": {
                    "techniques": {
                        "type": "array",
                        "items": {"type": "string", "enum": list(TAXONOMY)},
                        "minItems": 1,
                    }
                },
                "required": ["techniques"],
                "additionalProperties": False,
            }
        )

    def __call__(self, clue: Clue) -> set[str]:
        prompt = f"Clue: {clue.text} {clue.lengths}\nAnswer: {clue.answer}"
        with TemporaryDirectory() as empty:
            output = subprocess.run(
                [
                    "claude",
                    "-p",
                    "--model",
                    self.model,
                    "--output-format",
                    "json",
                    "--tools",
                    "",
                    "--strict-mcp-config",
                    "--no-session-persistence",
                    "--system-prompt",
                    LABEL,
                    "--json-schema",
                    self.schema,
                    prompt,
                ],
                cwd=empty,
                capture_output=True,
                text=True,
                check=True,
                timeout=600,
            ).stdout
        result = json.loads(output)
        if result.get("is_error"):
            raise ValueError(copy.labeller_failed(result.get("result", "")))
        return set(result["structured_output"]["techniques"])


def download(url: str) -> str:
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=60) as page:
        body: bytes = page.read()
        return body.decode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month", required=True, metavar=copy.MONTH)
    labeller = parser.add_mutually_exclusive_group()
    labeller.add_argument(
        "--labeller-model", default="claude-opus-5-5", metavar=copy.MODEL
    )
    labeller.add_argument("--no-labeller", action="store_true")
    args = parser.parse_args()
    try:
        month = date.fromisoformat(args.month + "-01").strftime("%Y-%m")
        counts = assign_month(
            data_root() / month,
            download,
            None if args.no_labeller else ClaudeLabeller(args.labeller_model),
        )
    except (subprocess.SubprocessError, KeyError) as exc:
        parser.error(copy.labeller_failed(str(exc)))
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(counts))
    return 1 if counts["pending"] or counts["flagged"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
