import json
import os
import subprocess
import sys
import unittest
from datetime import datetime
from email.message import Message
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from cryptic_bench.collection import collect

ARCHIVE = "https://www.theguardian.com/crosswords/series/cryptic"
SECOND = ARCHIVE + "?page=2"
BASE = "https://www.theguardian.com/crosswords/cryptic/"
NOW = datetime.fromisoformat("2026-04-30T23:05:00Z")  # May in London
WEEKDAYS = [
    1,
    2,
    3,
    6,
    7,
    8,
    9,
    10,
    13,
    14,
    15,
    16,
    17,
    20,
    21,
    22,
    23,
    24,
    27,
    28,
    29,
    30,
]
ENTRY = {
    "id": "1-across",
    "number": 1,
    "direction": "across",
    "group": ["1-across"],
    "clue": "Cold & sweet (3-5)",
    "solution": "ICECREAM",
    "length": 8,
}


def puzzle(
    number: int, instant: str, entries: list[dict[str, object]] | None = None
) -> str:
    data = {
        "id": f"crosswords/cryptic/{number}",
        "crosswordType": "cryptic",
        "webPublicationDate": int(datetime.fromisoformat(instant).timestamp() * 1000),
        "date": 0,
        "entries": [ENTRY] if entries is None else entries,
    }
    props = escape(json.dumps({"data": data}))
    return f'<gu-island name="CrosswordComponent" props="{props}"></gu-island>'


def archive(numbers: list[int]) -> str:
    return "".join(f'<a href="/crosswords/cryptic/{n}">Puzzle</a>' for n in numbers)


class CollectionTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.pages = {
            ARCHIVE: archive([200] + WEEKDAYS[:9:-1])
            + '<a href="/crosswords/prize/51">Prize</a><a href="?page=2">Next</a>',
            SECOND: archive(WEEKDAYS[9::-1] + [100]),
            BASE + "200": puzzle(200, "2026-04-30T23:00:00Z"),
            BASE + "100": puzzle(100, "2026-03-31T22:59:59Z"),
        }
        for day in WEEKDAYS:
            self.pages[BASE + str(day)] = puzzle(day, f"2026-04-{day:02}T12:00:00Z")
        self.pages[BASE + "1"] = puzzle(1, "2026-03-31T23:00:00Z")
        self.pages[BASE + "30"] = puzzle(30, "2026-04-30T22:59:59Z")

    def test_collects_previous_london_month_across_pages_despite_number_gaps(
        self,
    ) -> None:
        result = collect(self.root, now=NOW, fetch=self.pages.__getitem__)
        self.assertTrue(result.ready_for_review)
        record = json.loads((self.root / "2026-04/collection.json").read_text())
        self.assertEqual(record["gaps"], {})
        puzzles = record["puzzles"]
        self.assertEqual(puzzles[BASE + "200"]["result"], "outside_month")
        self.assertEqual(puzzles[BASE + "100"]["result"], "outside_month")
        self.assertEqual(len(puzzles), 24)
        for day in WEEKDAYS:
            item = puzzles[BASE + str(day)]
            self.assertEqual(item["published"], f"2026-04-{day:02}")
            self.assertEqual(item["result"], "collected")
            self.assertEqual(item["entries"], [ENTRY])

    def test_operator_must_account_for_each_missing_weekday(self) -> None:
        self.pages[SECOND] = archive([14, 13, 10, 9, 8, 7, 2, 1, 100])
        result = collect(self.root, now=NOW, fetch=self.pages.__getitem__)
        self.assertEqual(
            result.gaps,
            {"2026-04-03": "missing_weekday", "2026-04-06": "missing_weekday"},
        )
        self.assertFalse(result.ready_for_review)
        with self.assertRaises(ValueError):
            result.require_complete()
        decisions = {"2026-04-03": "No issue on Friday"}
        result = collect(
            self.root, now=NOW, fetch=self.pages.__getitem__, no_puzzle=decisions
        )
        self.assertEqual(result.gaps, {"2026-04-06": "missing_weekday"})
        result = collect(
            self.root,
            now=NOW,
            fetch=self.pages.__getitem__,
            no_puzzle={"2026-04-06": "No issue on Monday"},
        )
        result.require_complete()
        self.assertTrue(result.ready_for_review)
        self.assertEqual(result.no_puzzle["2026-04-03"], "No issue on Friday")

    def test_resumes_after_blocked_archive_then_missing_puzzle(self) -> None:
        def blocked(url: str) -> str:
            if url == SECOND:
                raise HTTPError(url, 403, "Forbidden", Message(), None)
            return self.pages[url]

        paused = collect(self.root, now=NOW, fetch=blocked)
        self.assertEqual(paused.gaps, {SECOND: "http_403"})
        self.assertFalse(paused.ready_for_review)
        self.pages.clear()

        def unavailable(url: str) -> str:
            self.assertEqual(url, BASE + "14")
            raise HTTPError(url, 404, "Not Found", Message(), None)

        saved = {SECOND: archive(WEEKDAYS[9::-1] + [100])}
        resumed = collect(self.root, now=NOW, fetch=unavailable, saved_pages=saved)
        self.assertEqual(resumed.gaps, {BASE + "14": "http_404"})
        self.assertEqual(resumed.puzzles[BASE + "14"]["result"], "http_404")
        self.assertEqual(resumed.puzzles[BASE + "13"]["result"], "pending")
        self.assertFalse(resumed.ready_for_review)

    def test_requires_newer_and_older_evidence_and_contiguous_pages(self) -> None:
        for first, second, gap in [
            ("<html>Blocked</html>", None, ARCHIVE),
            (archive([200, 30]) + '<a href="?page=3">Next</a>', None, SECOND),
            (archive(WEEKDAYS[::-1] + [100]), None, ARCHIVE),
            (
                archive([200]) + '<a href="?page=2">Next</a>',
                archive(WEEKDAYS[::-1]),
                ARCHIVE + "?page=3",
            ),
        ]:
            with self.subTest(first=first), TemporaryDirectory() as root:
                pages = {**self.pages, ARCHIVE: first}
                if second:
                    pages[SECOND] = second
                else:
                    del pages[SECOND]
                result = collect(Path(root), now=NOW, fetch=pages.__getitem__)
                self.assertIn(gap, result.gaps)
                self.assertFalse(result.ready_for_review)

    def test_partial_extraction_pauses_until_correct_saved_page(self) -> None:
        url = BASE + "3"
        original = self.pages.pop(url)
        instant = "2026-04-03T00:00:00Z"
        self.pages[url] = puzzle(
            3, instant, [ENTRY, {**ENTRY, "id": "2-down", "solution": None}]
        )
        result = collect(self.root, now=NOW, fetch=self.pages.__getitem__)
        self.assertEqual(result.gaps, {url: "incomplete_puzzle"})
        self.assertEqual(result.puzzles[url]["published"], "2026-04-03")
        self.assertNotIn("entries", result.puzzles[url])
        del self.pages[ARCHIVE], self.pages[SECOND], self.pages[url]
        for bad in [
            "<html>Blocked</html>",
            '<gu-island name="CrosswordComponent" props="{">',
            puzzle(44, instant),
            puzzle(3, instant, []),
            puzzle(3, instant, [dict(ENTRY, length=0)]),
            puzzle(3, instant, [dict(ENTRY, clue=" ")]),
            puzzle(3, instant, [dict(ENTRY, group=["1-across", "2-down"])]),
            puzzle(3, instant, [ENTRY, ENTRY]),
        ]:
            with self.subTest(html=bad):
                result = collect(
                    self.root,
                    now=NOW,
                    fetch=self.pages.__getitem__,
                    saved_pages={url: bad},
                )
                self.assertFalse(result.ready_for_review)
                self.assertIn(url, result.gaps)
        result = collect(
            self.root,
            now=NOW,
            fetch=self.pages.__getitem__,
            saved_pages={url: original},
        )
        self.assertTrue(result.ready_for_review)
        self.assertEqual(result.puzzles[url]["entries"], [ENTRY])

    def test_offline_command_resumes_a_private_month_from_saved_html(self) -> None:
        collect(self.root / "cryptic-bench", now=NOW, fetch=lambda url: "")
        command = [
            sys.executable,
            "-m",
            "cryptic_bench.collect",
            "--offline",
            "--month",
            "2026-04",
        ]
        env = dict(os.environ, XDG_DATA_HOME=str(self.root))
        paused = subprocess.run(
            command, check=False, env=env, capture_output=True, text=True
        )
        self.assertEqual(paused.returncode, 1, paused.stderr)
        self.assertIn(ARCHIVE, json.loads(paused.stdout)["gaps"])
        for index, (url, html) in enumerate(self.pages.items()):
            path = self.root / f"saved-{index}.html"
            path.write_text(html)
            command.extend(["--import-page", url, str(path)])
        complete = subprocess.run(
            command, check=False, env=env, capture_output=True, text=True
        )
        self.assertEqual(complete.returncode, 0, complete.stderr)
        self.assertTrue(json.loads(complete.stdout)["ready_for_review"])
        self.assertNotIn("ICECREAM", complete.stdout)
        self.assertNotIn("Cold", complete.stdout)

    def test_imports_missing_archive_and_keeps_weekday_gap_until_listed(self) -> None:
        first = self.pages.pop(ARCHIVE).split('<a href="?page=2">')[0]
        second = self.pages.pop(SECOND)
        self.pages[ARCHIVE] = first
        result = collect(self.root, now=NOW, fetch=self.pages.__getitem__)
        self.assertIn(SECOND, result.gaps)
        self.pages.pop(ARCHIVE)
        partial = archive(WEEKDAYS[9:0:-1] + [100])
        result = collect(
            self.root,
            now=NOW,
            fetch=self.pages.__getitem__,
            saved_pages={SECOND: partial},
        )
        self.assertEqual(result.gaps, {"2026-04-01": "missing_weekday"})
        result = collect(
            self.root,
            now=NOW,
            fetch=self.pages.__getitem__,
            saved_pages={SECOND: second},
        )
        self.assertTrue(result.ready_for_review)

    def test_saved_puzzle_can_fill_a_missing_weekday_offline(self) -> None:
        self.pages[SECOND] = archive(WEEKDAYS[9:0:-1] + [100])
        result = collect(self.root, now=NOW, fetch=self.pages.__getitem__)
        self.assertIn("2026-04-01", result.gaps)
        result = collect(
            self.root,
            now=NOW,
            fetch=None,
            saved_pages={BASE + "1": self.pages[BASE + "1"]},
        )
        self.assertTrue(result.ready_for_review)
        self.assertEqual(result.puzzles[BASE + "1"]["entries"], [ENTRY])
        self.assertTrue(collect(self.root, now=NOW, fetch=None).ready_for_review)

    def test_replacement_archive_can_prove_both_boundaries(self) -> None:
        self.pages[ARCHIVE] = archive([200, 30])
        paused = collect(self.root, now=NOW, fetch=self.pages.__getitem__)
        self.assertEqual(paused.gaps, {SECOND: "missing_archive"})
        restored = collect(
            self.root,
            now=NOW,
            fetch=self.pages.__getitem__,
            saved_pages={ARCHIVE: archive([200] + WEEKDAYS[::-1] + [100])},
        )
        self.assertTrue(restored.ready_for_review)
        self.assertEqual(restored.gaps, {})

    def test_invalid_publication_date_cannot_prove_a_boundary(self) -> None:
        url = BASE + "100"
        original = self.pages[url]
        self.pages[url] = original.replace("1774997999000", "false")
        result = collect(self.root, now=NOW, fetch=self.pages.__getitem__)
        self.assertEqual(result.gaps, {url: "incomplete_puzzle"})
        result = collect(self.root, now=NOW, fetch=None, saved_pages={url: original})
        result.require_complete()

    def test_checked_page_can_pass_missing_source_fields_to_review(self) -> None:
        url = BASE + "3"
        entries: list[dict[str, object]] = [
            ENTRY,
            {"id": "2-down", "clue": "Drink (3)"},
        ]
        for data, ready in [(entries, True), ([ENTRY, ENTRY], False)]:
            with self.subTest(data=data):
                result = collect(
                    self.root,
                    now=NOW,
                    fetch=self.pages.__getitem__,
                    checked_pages={url: puzzle(3, "2026-04-03T12:00:00Z", data)},
                )
                self.assertEqual(result.ready_for_review, ready)
                if ready:
                    self.assertEqual(result.puzzles[url]["entries"], entries)
