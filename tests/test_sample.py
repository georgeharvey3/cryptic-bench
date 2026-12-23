import json
import os
import subprocess
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory


class SampleTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "cryptic-bench"

    def test_operator_gets_separate_private_runs_and_aggregate_scores(self) -> None:
        ids = set()
        for _ in range(2):
            output = subprocess.check_output(
                [sys.executable, "-m", "cryptic_bench.sample"],
                env={**os.environ, "XDG_DATA_HOME": str(self.root.parent)},
            )
            summary = json.loads(output)
            ids.add(summary["run_id"])
            self.assertEqual(
                summary,
                {
                    "run_id": summary["run_id"],
                    "correct": 2,
                    "total": 4,
                    "percentage": 50,
                },
            )
            directory = self.root / "runs" / summary["run_id"]
            self.assertEqual(directory.stat().st_mode & 0o077, 0)
            snapshot = json.loads((directory / "snapshot.json").read_text())
            self.assertEqual(snapshot["run_id"], summary["run_id"])
            self.assertEqual(
                snapshot["code_revision"],
                subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], text=True
                ).strip(),
            )
            self.assertEqual(snapshot["setup"]["gpu"], "simulated")
            self.assertEqual(snapshot["setup"]["max_tokens"], 65536)
            self.assertEqual(snapshot["clues"][0]["answer"], "ICE CREAM")
        self.assertEqual(len(ids), 2)

    def test_gpu_observes_frozen_prompts_and_saved_requests_in_order(self) -> None:
        from cryptic_bench.run import Result, run
        from cryptic_bench.sample import CLUES, SETUP

        system = (
            "Solve the British cryptic crossword clue. The numbers in parentheses give "
            "the answer lengths. Commas separate words. Hyphens indicate hyphenated words. "
            "Return your best guess on one line, even if unsure. Use letters only. "
            "Omit spaces, hyphens, and punctuation. Give no explanation, label, or alternative answer."
        )
        users = [
            "Frozen dessert from cream and ice (3,5)",
            "Small car made from a tin and a can (3-3)",
            "Pet hidden in educate (3)",
            "Coffee shop (4)",
        ]
        ids = ["a1", "d2", "a3", "d4"]
        requests: list[Path] = []

        @dataclass(frozen=True)
        class GPUResult(Result):
            reasoning: str = "private reasoning"

        def gpu(request_id: str, messages: list[dict[str, str]]) -> Result:
            (directory,) = (self.root / "runs").iterdir()
            snapshot = json.loads((directory / "snapshot.json").read_text())
            self.assertEqual([c["clue_id"] for c in snapshot["clues"]], ids)
            index = len(requests)
            self.assertEqual(
                messages,
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": users[index]},
                ],
            )
            self.assertEqual(snapshot["clues"][index]["messages"], messages)
            messages.append({"role": "assistant", "content": "private reasoning"})
            if requests:
                self.assertIn("end_time", json.loads(requests[-1].read_text()))
            path = directory / "requests" / f"{request_id}.json"
            self.assertNotIn(path, requests)
            start = json.loads(path.read_text())
            self.assertTrue(start.pop("start_time"))
            self.assertEqual(
                start,
                {
                    "run_id": directory.name,
                    "model": "sample",
                    "clue_id": ids[index],
                    "request_id": request_id,
                },
            )
            requests.append(path)
            return GPUResult(" Dog! ", None, "stop")

        run(self.root, "2026-11", CLUES, SETUP, gpu)
        self.assertEqual(len(requests), 4)
        for path in requests:
            record = json.loads(path.read_text())
            self.assertLessEqual(record["start_time"], record["end_time"])
            self.assertEqual(record["final_answer"], " Dog! ")
            self.assertIsNone(record["token_count"])
            self.assertEqual(record["generation_status"], "generated")
            self.assertEqual(record["stop_reason"], "stop")
            self.assertEqual(record["score"], 0)
            self.assertNotIn("private reasoning", path.read_text())

    def test_scores_only_letters_of_the_whole_final_answer(self) -> None:
        from cryptic_bench.run import Clue, Result, run
        from cryptic_bench.sample import SETUP

        cases = [
            ("ICE CREAM", Result("ICE-CREAM!", 4, "stop"), 1),
            ("ICE CREAM", Result("Answer: ICE CREAM", 6, "stop"), 0),
            ("CAFE", Result("café", 2, "stop"), 1),
            ("AE", Result("Æ", 1, "stop"), 0),
            ("CATDOG", Result("CAT / DOG", 3, "stop"), 1),
            ("CAT", Result("CAT / DOG", 3, "stop"), 0),
            ("DOG", Result("CAT / DOG", 3, "stop"), 0),
            ("CAT", Result("CAT", 2, "refusal"), 0),
            ("CAT", Result("", 1, "stop"), 0),
            ("CAT", Result(None, 65536, "length"), 0),
            ("CAT", Result("ACT", 1, "stop"), 0),
            ("CAT", Result("CAT", None, "error", "unknown", "timeout"), 0),
        ]
        clues = tuple(
            Clue(str(i), f"Clue {i}", f"({len(key.replace(' ', ''))})", key)
            for i, (key, _, _) in enumerate(cases)
        )
        results = iter(result for _, result, _ in cases)
        summary = run(self.root, "2026-11", clues, SETUP, lambda *_: next(results))
        self.assertEqual(summary["correct"], 3)
        self.assertEqual(summary["total"], 12)
        self.assertEqual(summary["percentage"], 25)
        records = [
            json.loads(p.read_text()) for p in self.root.glob("runs/*/requests/*.json")
        ]
        self.assertEqual(len(records), 12)
        for record in records:
            _, result, expected = cases[int(record["clue_id"])]
            self.assertEqual(record["score"], expected)
            self.assertEqual(record["token_count"], result.token_count)
            self.assertEqual(record["error"], result.error)

    def test_rejects_duplicate_ids_before_submission(self) -> None:
        from cryptic_bench.run import run
        from cryptic_bench.sample import CLUES, SETUP

        with self.assertRaises(ValueError):
            run(
                self.root,
                "2026-11",
                (CLUES[0], CLUES[0]),
                SETUP,
                lambda *_: self.fail(),
            )
