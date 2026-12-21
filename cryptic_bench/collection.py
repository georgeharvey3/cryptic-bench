import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from typing import Any, TypedDict
from urllib.error import HTTPError

from .guardian import ARCHIVE, LONDON, PUZZLE, Archive, Crossword, validate_entries


class ArchivePage(TypedDict):
    puzzles: list[str]
    has_next: bool


@dataclass
class Collection:
    month: str
    coverage_complete: bool = False
    archives: dict[str, ArchivePage] = field(default_factory=dict)
    puzzles: dict[str, dict[str, Any]] = field(default_factory=dict)
    gaps: dict[str, str] = field(default_factory=dict)
    no_puzzle: dict[str, str] = field(default_factory=dict)

    @property
    def ready_for_review(self) -> bool:
        return self.coverage_complete and not self.gaps

    def require_complete(self) -> None:
        if not self.ready_for_review:
            raise ValueError(self.gaps)

    def review_weekdays(
        self, start: date, end: date, decisions: dict[str, str]
    ) -> None:
        dates = {p["published"] for p in self.puzzles.values()}
        for offset in range((end - start).days):
            day = start + timedelta(days=offset)
            key = day.isoformat()
            self.gaps.pop(key, None)
            if day.weekday() >= 5 or key in dates:
                self.no_puzzle.pop(key, None)
            elif reason := decisions.get(key, self.no_puzzle.get(key, "")).strip():
                self.no_puzzle[key] = reason
            else:
                self.gaps[key] = "missing_weekday"


class Gap(Exception):
    def __init__(self, url: str, reason: str):
        self.url = url
        self.reason = reason


def _extract(
    record: dict[str, Any], url: str, html: str, start: date, end: date, checked: bool
) -> None:
    record.pop("entries", None)
    try:
        puzzle = Crossword(html)
        puzzle.check_identity(url)
        published = puzzle.published
        record["published"] = published.isoformat()
        if not start <= published < end:
            record["result"] = "outside_month"
            return
        validate_entries(puzzle.data["entries"], checked=checked)
        record.update(
            result="collected",
            entries=puzzle.data["entries"],
            instructions=puzzle.data.get("instructions"),
        )
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise Gap(url, "incomplete_puzzle") from exc


def _scan(
    result: Collection,
    start: date,
    end: date,
    fetch: Callable[[str], str] | None,
    saved: dict[str, str],
    checked: set[str],
) -> None:
    def read(url: str) -> str:
        if url in saved:
            return saved.pop(url)
        if fetch is None:
            raise Gap(url, result.gaps.get(url, "missing_page"))
        try:
            return fetch(url)
        except HTTPError as exc:
            raise Gap(url, f"http_{exc.code}") from exc
        except (OSError, HTTPException, UnicodeError) as exc:
            raise Gap(url, "access_failed") from exc

    def read_puzzle(link: str) -> date:
        record = result.puzzles[link]
        if record["result"] not in ("collected", "outside_month") or link in saved:
            _extract(record, link, read(link), start, end, link in checked)
            result.gaps.pop(link, None)
        return date.fromisoformat(record["published"])

    page = 1
    seen: set[str] = set()
    while True:
        url = ARCHIVE if page == 1 else f"{ARCHIVE}?page={page}"
        next_url = f"{ARCHIVE}?page={page + 1}"
        if url not in result.archives or url in saved or url in result.gaps:
            html = read(url)
            try:
                archive = Archive(url, html)
            except ValueError as exc:
                raise Gap(url, "incomplete_archive") from exc
            if not set(archive.puzzles) - seen:
                raise Gap(url, "missing_archive")
            # A replacement archive must not erase any previously listed puzzle.
            links = archive.puzzles
            if url in result.archives:
                links.extend(result.archives[url]["puzzles"])
            result.archives[url] = {
                "puzzles": list(dict.fromkeys(links)),
                "has_next": next_url in archive.links,
            }
            result.gaps.pop(url, None)

        listing = result.archives[url]
        seen.update(listing["puzzles"])
        for link in listing["puzzles"]:
            result.puzzles.setdefault(link, {"result": "pending", "published": None})
        dates = [read_puzzle(link) for link in listing["puzzles"]]

        if page == 1 and max(dates) < end:
            raise Gap(url, "missing_upper_boundary")
        if min(dates) < start and next_url not in result.archives:
            # A corrected page can span the boundary without the missing next page.
            result.gaps.pop(next_url, None)
            break
        if (
            not listing["has_next"]
            and next_url not in saved
            and next_url not in result.archives
        ):
            raise Gap(next_url, "missing_archive")
        page += 1

    # Operators can find an omitted puzzle while investigating a missing weekday.
    for link in list(saved):
        if PUZZLE.fullmatch(link):
            result.puzzles.setdefault(link, {"result": "pending", "published": None})
            read_puzzle(link)


def collect(
    root: Path,
    *,
    now: datetime,
    fetch: Callable[[str], str] | None,
    resume: str | None = None,
    saved_pages: dict[str, str] | None = None,
    checked_pages: dict[str, str] | None = None,
    no_puzzle: dict[str, str] | None = None,
) -> Collection:
    end = now.astimezone(LONDON).date().replace(day=1)
    start = (end - timedelta(days=1)).replace(day=1)
    if resume:
        start = date.fromisoformat(resume + "-01")
        end = (start + timedelta(days=31)).replace(day=1)
    month = start.strftime("%Y-%m")
    directory = root / month
    path = directory / "collection.json"
    if resume or path.exists():
        result = Collection(**json.loads(path.read_text()))
    else:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        result = Collection(month)

    result.coverage_complete = False
    try:
        checked = checked_pages or {}
        _scan(result, start, end, fetch, (saved_pages or {}) | checked, set(checked))
    except Gap as gap:
        result.gaps[gap.url] = gap.reason
        if gap.url in result.puzzles:
            result.puzzles[gap.url]["result"] = gap.reason
    else:
        result.coverage_complete = True
        result.review_weekdays(start, end, no_puzzle or {})

    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(result), indent=2))
    temporary.replace(path)
    return result
