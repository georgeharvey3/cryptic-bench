import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptic_bench.collection import collect
from cryptic_bench.review import review_month
from tests.test_collection import ARCHIVE, BASE, ENTRY, NOW, WEEKDAYS, archive, puzzle

LEAD = BASE + "1#1-across"
NOTICE = "https://www.theguardian.com/news/corrections"


class FreezeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        data = self.root / "cryptic-bench"
        self.directory = data / "2026-04"
        self.review = self.directory / "review.json"
        self.frozen = self.directory / "frozen.json"
        group = ["1-across", "2-down"]
        pages = {
            ARCHIVE: archive([200, 1, 100]),
            BASE + "200": puzzle(200, "2026-05-01T12:00:00Z"),
            BASE + "100": puzzle(100, "2026-03-31T12:00:00Z"),
            BASE + "1": puzzle(
                1,
                "2026-04-01T12:00:00Z",
                [
                    dict(ENTRY, group=group, solution="ICE", length=3),
                    dict(
                        ENTRY,
                        group=group,
                        id="2-down",
                        clue="See 1",
                        solution="CREAM",
                        length=5,
                    ),
                    dict(
                        ENTRY,
                        group=[],
                        id="3-down",
                        clue="Pet (3)",
                        solution="CAT",
                        length=3,
                    ),
                ],
            ),
        }
        collect(
            data,
            now=NOW,
            fetch=pages.__getitem__,
            no_puzzle={f"2026-04-{d:02}": "holiday" for d in WEEKDAYS[1:]},
        )
        review_month(self.directory)

    def launch(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "cryptic_bench.freeze", "--month", "2026-04", *args],
            env={**os.environ, "XDG_DATA_HOME": str(self.root)},
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def keep(self):
        review = json.loads(self.review.read_text())
        for item in review["items"].values():
            item["decision"] = "keep"
        self.review.write_text(json.dumps(review))
        review_month(self.directory)

    def test_only_explicit_approval_of_complete_review_freezes_once(self):
        self.assertNotEqual(self.launch("--approve").returncode, 0)
        self.keep()
        self.assertNotEqual(self.launch().returncode, 0)
        path = self.directory / "collection.json"
        original = path.read_text()
        path.write_text(
            json.dumps(json.loads(original) | {"gaps": {"missing": "missing_page"}})
        )
        self.assertNotEqual(self.launch("--approve").returncode, 0)
        self.assertFalse(self.frozen.exists())
        path.write_text(original)
        result = self.launch("--approve")
        self.assertEqual(result.returncode, 0, result.stderr)
        frozen = json.loads(self.frozen.read_text())
        self.assertIs(frozen["approved"], True)
        self.assertEqual(
            [c["clue_id"] for c in frozen["clues"]], [LEAD, BASE + "1#3-down"]
        )
        self.assertNotEqual(self.launch("--approve").returncode, 0)

    def correct(self, **changes):
        review = json.loads(self.review.read_text())
        review["items"][LEAD]["corrections"] = {"2-down": changes}
        self.review.write_text(json.dumps(review))
        return review_month(self.directory)

    def test_correction_requires_new_decision_valid_lengths_and_source(self):
        self.keep()
        self.assertEqual(self.correct(solution="CUBES")["pending"], 1)
        self.keep()
        self.assertNotEqual(self.launch("--approve").returncode, 0)
        self.correct(solution="CUBES", sources=["no link"])
        self.keep()
        self.assertNotEqual(self.launch("--approve").returncode, 0)
        self.correct(solution="CUBE", sources=[NOTICE])
        self.keep()
        self.assertNotEqual(self.launch("--approve").returncode, 0)
        self.correct(solution="CUBES", sources=[NOTICE, BASE + "1"])
        self.assertNotEqual(self.launch("--approve").returncode, 0)
        self.keep()
        result = self.launch("--approve")
        self.assertEqual(result.returncode, 0, result.stderr)
        frozen = json.loads(self.frozen.read_text())
        self.assertEqual(
            frozen["items"][LEAD]["corrections"]["2-down"]["sources"],
            [NOTICE, BASE + "1"],
        )
        self.assertEqual(frozen["clues"][0]["answer"], "ICECUBES")

    def test_late_correction_preserves_split_request_and_score(self):
        self.keep()
        self.assertEqual(self.launch("--approve").returncode, 0)
        original = self.frozen.read_bytes()

        def sample():
            result = json.loads(
                subprocess.check_output(
                    [sys.executable, "-m", "cryptic_bench.sample", self.frozen],
                    env={**os.environ, "XDG_DATA_HOME": str(self.root)},
                )
            )
            self.assertEqual((result["correct"], result["total"]), (1, 2))
            run = self.directory.parent / "runs" / result["run_id"]
            return json.loads((run / "snapshot.json").read_text())["clues"]

        before = sample()
        self.assertEqual(
            [c["messages"][1]["content"] for c in before],
            ["Cold & sweet (3-5)", "Pet (3)"],
        )
        result = self.launch("--late-correction", LEAD, NOTICE, "Answer is ICE CUBES")
        self.assertEqual(result.returncode, 0, result.stderr)
        note = json.loads((self.directory / "late-corrections.jsonl").read_text())
        self.assertEqual(note["source"], NOTICE)
        self.assertEqual(note["clue_id"], LEAD)
        self.assertEqual(note["correction"], "Answer is ICE CUBES")
        self.assertEqual(self.frozen.read_bytes(), original)
        self.assertEqual(sample(), before)

    def test_operator_can_recheck_sources_before_approval(self):
        path = self.directory / "collection.json"
        data = json.loads(path.read_text())
        data["puzzles"][BASE + "1"]["instructions"] = "Read the perimeter"
        path.write_text(json.dumps(data))
        result = self.launch("--preview")
        self.assertEqual(result.returncode, 0, result.stderr)
        preview = json.loads(result.stdout)
        self.assertEqual(preview["puzzles"], {BASE + "1": "Read the perimeter"})
        self.assertIn("corrections-and-clarifications", preview["notices"])
        self.assertFalse(self.frozen.exists())
