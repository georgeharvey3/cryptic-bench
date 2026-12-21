import json
import re
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
SITE = "https://www.theguardian.com"
ARCHIVE = SITE + "/crosswords/series/cryptic"
PUZZLE = re.compile(re.escape(SITE) + r"/crosswords/cryptic/[0-9]+")


class Archive(HTMLParser):
    def __init__(self, url: str, html: str):
        super().__init__()
        self.url = url
        self.puzzles: list[str] = []
        self.links: set[str] = set()
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        href = dict(attrs).get("href")
        if tag != "a" or not href:
            return
        link = urlsplit(urljoin(self.url, href))
        if link.netloc != "www.theguardian.com":
            return
        self.links.add(link.geturl())
        puzzle = SITE + link.path.rstrip("/")
        if PUZZLE.fullmatch(puzzle):
            self.puzzles.append(puzzle)


class Crossword(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.data: dict[str, Any] = {}
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "gu-island" and attributes.get("name") == "CrosswordComponent":
            self.data = json.loads(attributes.get("props") or "")["data"]

        if attributes.get("data-crossword"):
            self.data = json.loads(attributes["data-crossword"] or "")

    def check_identity(self, url: str) -> None:
        if not isinstance(self.data, dict) or self.data["crosswordType"] != "cryptic":
            raise ValueError
        if self.data["id"] != url.removeprefix(SITE + "/"):
            raise ValueError

    @property
    def published(self) -> date:
        timestamp = self.data["webPublicationDate"]
        if type(timestamp) is not int or timestamp <= 0:
            raise ValueError
        return datetime.fromtimestamp(timestamp / 1000, LONDON).date()


def validate_entries(entries: list[dict[str, Any]], *, checked: bool = False) -> None:
    if not isinstance(entries, list) or not entries:
        raise ValueError
    ids: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise TypeError
        key = entry["id"]
        if not re.fullmatch(r"[1-9][0-9]*-(across|down)", key) or key in ids:
            raise ValueError
        ids.add(key)
        for field in ("clue",) if checked else ("clue", "solution"):
            if not isinstance(entry[field], str) or not entry[field].strip():
                raise ValueError
        if not checked and (type(entry["length"]) is not int or entry["length"] <= 0):
            raise ValueError
    for entry in entries:
        group = entry.get("group", [])
        if not isinstance(group, list) or not ids.issuperset(group):
            raise ValueError
