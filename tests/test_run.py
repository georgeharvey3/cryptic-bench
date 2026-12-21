import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from cryptic_bench.run import Clue, Paused, Result, run
from cryptic_bench.sample import SETUP

CLUES = tuple(Clue(f"c{i:02}", f"Clue {i}", "(3)", "CAT") for i in range(20))
RIGHT = Result("CAT", 5, "stop")


class Lost(Exception):
    pass


class ConcurrentRunTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lock = threading.Lock()
        self.active = 0
        self.peak = 0
        self.sent: list[str] = []

    def records(self):
        (run_dir,) = (self.root / "runs").iterdir()
        files = (run_dir / "requests").glob("*.json")
        return run_dir.name, [json.loads(f.read_text()) for f in files]

    def gpu(self, answer=lambda request_id: RIGHT, delay=0.02):
        def submit(request_id, messages):
            with self.lock:
                self.active += 1
                self.peak = max(self.peak, self.active)
                self.sent.append(request_id)
            try:
                time.sleep(delay)
                return answer(request_id)
            finally:
                with self.lock:
                    self.active -= 1

        return submit

    def test_never_more_than_the_limit_in_flight(self):
        summary = run(self.root, "2026-11", CLUES, SETUP, self.gpu(), concurrency=4)
        self.assertEqual(summary["correct"], 20)
        self.assertEqual(self.peak, 4)
        _, records = self.records()
        self.assertEqual(len(records), 20)
        self.assertEqual({r["clue_id"] for r in records}, {c.clue_id for c in CLUES})

    def test_interruption_stops_new_requests_and_keeps_each_pending(self):
        barrier = threading.Barrier(4)

        def lost(request_id):
            barrier.wait(timeout=5)
            raise Lost(request_id)

        with self.assertRaises(Lost):
            run(self.root, "2026-11", CLUES, SETUP, self.gpu(lost), concurrency=4)
        run_id, records = self.records()
        self.assertEqual(len(self.sent), 4)
        self.assertEqual(len(records), 4)
        self.assertTrue(all("end_time" not in r for r in records))

        recovered = []

        def recover(request_id):
            recovered.append(request_id)
            return RIGHT

        self.sent.clear()
        summary = run(
            self.root,
            "2026-11",
            CLUES,
            SETUP,
            self.gpu(),
            resume=run_id,
            recover=recover,
            concurrency=4,
        )
        self.assertEqual(summary["correct"], 20)
        self.assertEqual(sorted(recovered), sorted(r["request_id"] for r in records))
        self.assertEqual(len(self.sent), 16)
        _, records = self.records()
        self.assertEqual(len(records), 20)
        self.assertTrue(all("score" in r for r in records))

    def test_proven_zero_token_failure_pauses_before_any_retry(self):
        barrier = threading.Barrier(3)

        def lost(request_id):
            barrier.wait(timeout=5)
            raise Lost(request_id)

        with self.assertRaises(Lost):
            run(self.root, "2026-11", CLUES[:3], SETUP, self.gpu(lost), concurrency=3)
        run_id, pending = self.records()
        failed = {pending[0]["request_id"], pending[1]["request_id"]}

        def recover(request_id):
            if request_id in failed:
                proof = {
                    "request_id": request_id,
                    "failure": "not_generated",
                    "token_count": 0,
                }
                return Result(None, 0, "error", "not_generated", "gpu", proof)
            return RIGHT

        self.sent.clear()
        with self.assertRaises(Paused):
            run(
                self.root,
                "2026-11",
                CLUES[:3],
                SETUP,
                self.gpu(),
                resume=run_id,
                recover=recover,
                concurrency=3,
            )
        self.assertEqual(self.sent, [])
        _, records = self.records()
        self.assertEqual(sum("proof" in r for r in records), 2)
        self.assertEqual(sum("score" in r for r in records), 1)

        summary = run(
            self.root,
            "2026-11",
            CLUES[:3],
            SETUP,
            self.gpu(),
            resume=run_id,
            concurrency=3,
        )
        self.assertEqual(summary["correct"], 3)
        self.assertEqual(len(self.sent), 2)
        _, records = self.records()
        retries = [r for r in records if "retry_of" in r]
        self.assertEqual({r["retry_of"] for r in retries}, failed)
        scored = [r["clue_id"] for r in records if "score" in r]
        self.assertEqual(sorted(scored), sorted(c.clue_id for c in CLUES[:3]))
