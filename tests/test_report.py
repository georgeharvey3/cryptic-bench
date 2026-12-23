import json
import tempfile
import unittest
from pathlib import Path

from cryptic_bench import report
from cryptic_bench.run import Clue, messages
from cryptic_bench.sample import SETUP


class ReportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.readme = self.root / "README.md"
        self.readme.write_text("# Bench\n\n<!-- monthly reports -->\n\nOther content\n")
        self.page = self.root / "reports/2026-11.md"

    def records(self, model, scores, month="2026-11"):
        directory = self.root / model
        requests = directory / "requests"
        requests.mkdir(parents=True)
        clues = []
        for i, score in enumerate(scores):
            clue = Clue(f"private-id-{i}", "private clue", "(6)", "SECRET")
            clues.append({**vars(clue), "messages": messages(clue)})
            record = {
                "run_id": model,
                "model": model,
                "clue_id": clue.clue_id,
                "final_answer": "private response",
                "score": score,
            }
            (requests / f"{i}.json").write_text(json.dumps(record))
        snapshot = {
            "run_id": model,
            "month": month,
            "clues": clues,
            "setup": dict(SETUP, model=model, gpu="private hardware"),
        }
        (directory / "snapshot.json").write_text(json.dumps(snapshot))
        return directory

    def test_progress_counts_zero_and_hides_scores_and_private_data(self):
        run = self.records("Alpha", [1, 0, None])
        report.publish(self.root, [run])
        page = self.page.read_text()
        self.assertIn("| Alpha | Incomplete · 2/3 scored |", page)
        self.assertNotIn("1/3", page)
        self.assertNotIn("%", page)
        self.assertNotRegex(page + self.readme.read_text(), "private|SECRET")

    def test_resume_updates_one_link_and_keeps_earlier_report(self):
        old = report.publish(self.root, [self.records("Old", [0], "2026-10")])
        original = old.read_bytes()
        run = self.records("Alpha", [1] * 37 + [0] * 82 + [None])
        beta = self.records("Beta", [None] * 120)
        report.publish(self.root, [run, beta])
        self.assertIn("119/120 scored", self.page.read_text())
        last = run / "requests/119.json"
        last.write_text(json.dumps(dict(json.loads(last.read_text()), score=0)))
        report.publish(self.root, [run, beta])
        page = self.page.read_text()
        self.assertIn("| Alpha | 37/120 correct · 30.8% |", page)
        self.assertIn("| Beta | Incomplete · 0/120 scored |", page)
        self.assertNotIn("119/120", page)
        self.assertEqual(old.read_bytes(), original)
        index = self.readme.read_text()
        for month in ("2026-10", "2026-11"):
            self.assertEqual(index.count(f"[{month}](reports/{month}.md)"), 1)
        self.assertIn("Other content", index)

    def test_method_uses_public_settings_and_prompt_templates(self):
        from cryptic_bench.run import SYSTEM

        report.publish(self.root, [self.records("Alpha", [0])])
        page = self.page.read_text()
        for detail in (
            "Guardian standard Cryptic",
            "2026-11",
            "Europe/London",
            "earliest",
            "corrections",
            "frozen",
            SYSTEM,
            "{clue} {lengths}",
            "Alpha",
            "Revision",
            "Quantization",
            "none",
            "75/100",
            "65536",
            "1.0",
            "top_p",
            "0.95",
            "fresh conversation",
            "crossing letters",
            "zero generated tokens",
            "unknown",
            "accents",
            "Æ",
            "100 ×",
            (
                "Each score covers one unaided attempt per clue. Months differ in "
                "difficulty. Prior exposure to published clues is unknown."
            ),
        ):
            self.assertIn(detail, page)

    def test_rejects_duplicate_score_and_different_frozen_sets(self):
        run = self.records("Alpha", [0, None])
        other = self.records("Beta", [0])
        with self.assertRaises(ValueError):
            report.publish(self.root, [run, other])
        requests = run / "requests"
        (requests / "extra.json").write_bytes((requests / "0.json").read_bytes())
        with self.assertRaises(ValueError):
            report.publish(self.root, [run])
        self.assertFalse(self.page.exists())

    def test_rejects_changed_prompts_and_markdown_in_settings(self):
        run = self.records("Alpha", [1])
        path = run / "snapshot.json"
        data = json.loads(path.read_text())
        data["setup"]["revision"] = "rev\n# private"
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            report.publish(self.root, [run])
        data["setup"]["revision"] = "rev"
        data["clues"][0]["messages"][0]["content"] = "changed"
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            report.publish(self.root, [run])
        self.assertFalse(self.page.exists())


class TechniqueReportTest(unittest.TestCase):
    setUp = ReportTest.setUp
    records = ReportTest.records

    def techniques(self, lists, labeller="claude-opus-5-5", **extra):
        items = {
            f"private-id-{i}": {
                "techniques": {name: ["code"] for name in names},
                "text": "private clue",
                "answer": "SECRET",
            }
            for i, names in enumerate(lists)
        }
        data = {
            "month": "2026-11",
            "labeller": labeller,
            "items": items,
            "pending": [],
            "flagged": [],
            **extra,
        }
        path = self.root / "private/techniques.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data))
        return path

    LISTS = (["anagram"], ["anagram", "charade"], ["charade"], ["hidden word"])

    def test_accuracy_and_interval_for_each_technique(self):
        alpha = self.records("Alpha", [1, 1, 0, 0])
        beta = self.records("Beta", [1, None, 0, 0])
        path = self.techniques(self.LISTS)
        report.publish(self.root, [alpha, beta], path)
        page = self.page.read_text()
        self.assertIn("| Technique | Clues | Alpha | Beta |", page)
        self.assertIn("| anagram | 2 | 100.0% (34.2–100.0) | — |", page)
        self.assertIn("| charade | 2 | 50.0% (9.5–90.5) | — |", page)
        self.assertIn("| hidden word | 1 | 0.0% (0.0–79.3) | — |", page)
        self.assertIn("| spoonerism | 0 | — | — |", page)
        self.assertNotRegex(page, "private|SECRET|claude")

        coefficients = json.loads((path.parent / "regression.json").read_text())
        self.assertEqual(coefficients.keys(), {"Alpha"})
        alpha_fit = coefficients["Alpha"]["coefficients"]
        self.assertGreater(alpha_fit["anagram"], alpha_fit["hidden word"])
        self.assertNotIn("spoonerism", alpha_fit)

    def test_rejects_unreviewed_mismatched_or_same_family_labels(self):
        alpha = self.records("Alpha", [1, 1, 0, 0])
        for path in (
            self.techniques(self.LISTS, flagged=["private-id-0"]),
            self.techniques(self.LISTS, pending=["private-id-0"]),
            self.techniques(self.LISTS[:3]),
            self.techniques(self.LISTS, labeller="alpha-2"),
        ):
            with self.assertRaises(ValueError):
                report.publish(self.root, [alpha], path)
        self.assertFalse(self.page.exists())
