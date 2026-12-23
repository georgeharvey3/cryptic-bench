import json
import os
import subprocess
import sys
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from cryptic_bench.run import SYSTEM


class DeepSeekTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.runs = self.root / "cryptic-bench/runs"
        self.frozen = self.root / "frozen.json"
        self.setup = self.root / "setup.json"
        self.clues = [
            {
                "clue_id": "z",
                "text": "Coffee shop (4)",
                "lengths": "(4)",
                "answer": "CAFE",
            },
            {"clue_id": "a", "text": "Pet", "lengths": "(3)", "answer": "CAT"},
        ]
        self.frozen.write_text(
            json.dumps({"month": "2026-11", "approved": True, "clues": self.clues})
        )
        self.metadata = {
            "model": "DeepSeek-V4.1-Flash",
            "revision": "a" * 40,
            "engine": "vLLM",
            "engine_version": "1.2",
            "gpu": "H100",
            "quantization": "FP8",
            "sha256": {"weights": "b" * 64},
            "served_model": "deployment",
            "defaults": {"top_k": 0},
            "reasoning_effort": 75,
            "temperature": 1.0,
            "top_p": 0.95,
            "max_tokens": 65536,
        }
        self.setup.write_text(json.dumps(self.metadata))
        self.status = 200
        self.requests: list[dict] = []
        self.responses: list[dict] = [
            {
                "choices": [
                    {
                        "message": {"content": "Café!", "reasoning_content": "hidden"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"completion_tokens": 10},
            },
            {
                "choices": [{"message": {"content": None}, "finish_reason": "length"}],
                "usage": {"completion_tokens": 65536},
            },
        ]
        test = self

        class GPU(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                request_id = self.headers["X-Request-Id"]
                (directory,) = test.runs.iterdir()
                path = directory / "requests" / f"{request_id}.json"
                test.requests.append(
                    {
                        "path": self.path,
                        "auth": self.headers["Authorization"],
                        "body": json.loads(
                            self.rfile.read(int(self.headers["Content-Length"]))
                        ),
                        "snapshot": json.loads(
                            (directory / "snapshot.json").read_text()
                        ),
                        "record": json.loads(path.read_text()),
                        "file": path,
                    }
                )
                self.send_response(test.status)
                self.end_headers()
                self.wfile.write(json.dumps(test.responses.pop(0)).encode())

            def log_message(self, *args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), GPU)
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def launch(
        self, *flags: str, sample: bool = False, concurrency: str | None = "1"
    ) -> subprocess.CompletedProcess[str]:
        # One request at a time keeps the order of the fake GPU responses fixed.
        limit = ["--concurrency", concurrency] if concurrency else []
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "cryptic_bench.deepseek",
                *([] if sample else [self.frozen, self.setup]),
                *flags,
                *limit,
            ],
            env={
                **os.environ,
                "XDG_DATA_HOME": str(self.root),
                "OPENAI_COMPATIBLE_API_BASE": f"http://127.0.0.1:{self.server.server_port}/v1/",
                "OPENAI_COMPATIBLE_API_KEY": "secret",
            },
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_requires_operator_confirmation_and_complete_setup(self) -> None:
        self.assertEqual(self.launch().returncode, 2)
        changes: list[dict[str, object]] = [
            {"revision": " "},
            {"revision": "latest"},
            {"engine_version": "<version>"},
            {"defaults": {"best_of": 2}},
            {"sha256": {}},
            {"sha256": {"a": "bad"}},
            {"model": "other"},
            {"max_tokens": 32768},
            {"defaults": {"temperature": 0}},
        ]
        for change in changes:
            with self.subTest(change=change):
                self.setup.write_text(json.dumps({**self.metadata, **change}))
                self.assertEqual(self.launch("--verified").returncode, 2)
        self.assertFalse(self.runs.exists())
        self.assertEqual(self.requests, [])

    def test_snapshot_and_request_exist_before_each_isolated_submission(self) -> None:
        result = self.launch("--verified")
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["correct"], 1)
        self.assertEqual(summary["total"], 2)
        self.assertEqual(len(self.requests), 2)
        for i, request in enumerate(self.requests):
            messages = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": ["Coffee shop (4)", "Pet (3)"][i]},
            ]
            self.assertEqual(request["path"], "/v1/chat/completions")
            self.assertEqual(request["auth"], "Bearer secret")
            self.assertEqual(
                request["body"],
                {
                    "model": "deployment",
                    "messages": messages,
                    "reasoning_effort": "high",
                    "temperature": 1.0,
                    "top_p": 0.95,
                    "max_tokens": 65536,
                },
            )
            snapshot = request["snapshot"]
            self.assertEqual(snapshot["setup"], {**self.metadata, "verified": True})
            self.assertEqual(snapshot["run_id"], summary["run_id"])
            self.assertEqual(snapshot["month"], "2026-11")
            self.assertEqual(
                snapshot["clues"][i], {**self.clues[i], "messages": messages}
            )
            self.assertTrue(snapshot["code_revision"])
            self.assertEqual(request["record"]["clue_id"], self.clues[i]["clue_id"])
            self.assertEqual(request["record"]["request_id"], request["file"].stem)
            self.assertNotIn("score", request["record"])
            record = json.loads(request["file"].read_text())
            self.assertEqual(record["score"], [1, 0][i])
            self.assertEqual(record["token_count"], [10, 65536][i])
            self.assertEqual(record["final_answer"], ["Café!", None][i])
            self.assertEqual(record["stop_reason"], ["stop", "length"][i])
        for path in self.runs.rglob("*.json"):
            self.assertNotRegex(path.read_text(), "secret|hidden")

    def test_unapproved_input_never_reaches_gpu(self) -> None:
        self.frozen.write_text(
            json.dumps({"month": "2026-11", "approved": False, "clues": self.clues})
        )
        self.assertEqual(self.launch("--verified").returncode, 2)
        self.assertFalse(self.runs.exists())
        self.assertFalse(self.requests)

    def test_refusal_and_reasoning_only_count_as_attempts(self) -> None:
        self.responses[0]["choices"][0]["message"]["refusal"] = "refused"
        self.responses[1] = {
            "choices": [
                {
                    "message": {"content": None, "reasoning": "hidden"},
                    "finish_reason": "length",
                }
            ]
        }
        result = self.launch("--verified")
        self.assertEqual(json.loads(result.stdout)["correct"], 0)
        self.assertEqual(len(self.requests), 2)
        second = json.loads(self.requests[1]["file"].read_text())
        self.assertIsNone(second["token_count"])
        self.assertEqual(second["generation_status"], "generated")
        self.assertNotIn("hidden", str(second))

    def test_uncertain_submission_stays_pending_without_retry(self) -> None:
        self.responses[0] = {"error": "hidden"}
        result = self.launch("--verified")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("hidden", result.stderr)
        self.assertEqual(len(self.requests), 1)
        request = self.requests[0]
        self.assertEqual(json.loads(request["file"].read_text()), request["record"])

    def test_multiple_choices_stop_the_run(self) -> None:
        self.responses[0]["choices"] *= 2
        result = self.launch("--verified")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(self.requests), 1)
        self.assertNotIn("score", json.loads(self.requests[0]["file"].read_text()))

    def test_api_only_runs_synthetic_clues_without_setup(self) -> None:
        self.responses *= 2
        self.setup.unlink()
        self.frozen.unlink()
        result = self.launch("--api-only", sample=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIs(json.loads(result.stdout)["verified"], False)
        self.assertEqual(len(self.requests), 4)
        setup = self.requests[0]["snapshot"]["setup"]
        self.assertIs(setup["verified"], False)
        for field in (
            "revision",
            "engine",
            "engine_version",
            "gpu",
            "quantization",
            "sha256",
            "defaults",
        ):
            self.assertEqual(setup[field], "unknown")
        for request in self.requests:
            self.assertEqual(request["body"]["model"], "DeepSeek-V4.1-Flash")
            self.assertEqual(request["body"]["max_tokens"], 65536)

    def test_api_only_cannot_claim_verification(self) -> None:
        self.assertEqual(self.launch("--verified", "--api-only").returncode, 2)
        self.assertEqual(self.launch("--verified", sample=True).returncode, 2)
        self.assertFalse(self.requests)

    def test_api_only_accepts_an_approved_set(self) -> None:
        result = self.launch("--api-only", str(self.frozen), sample=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["total"], 2)
        self.assertEqual(
            self.requests[0]["body"]["messages"][1]["content"], "Coffee shop (4)"
        )

    def test_api_only_failure_identifies_request_without_gpu_logs(self) -> None:
        self.status = 401
        result = self.launch("--api-only", sample=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(
            json.loads(result.stderr),
            {
                "request_id": self.requests[0]["record"]["request_id"],
                "error": "HTTP 401",
            },
        )

    def interrupt(self) -> None:
        self.log = self.root / "gpu.jsonl"
        self.responses.insert(0, {})
        self.assertEqual(self.launch("--verified").returncode, 1)
        self.pending = self.requests[-1]["file"]
        self.run_id = self.pending.parents[1].name

    def resume(self, **event: object) -> subprocess.CompletedProcess[str]:
        self.log.write_text(json.dumps({"request_id": self.pending.stem, **event}))
        return self.launch(
            "--verified", "--resume", self.run_id, "--gpu-log", str(self.log)
        )

    def test_resume_scores_logged_response_once(self) -> None:
        self.interrupt()
        result = self.resume(response=self.responses.pop(0))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["correct"], 1)
        original = self.pending.read_text()
        self.assertEqual(json.loads(original)["final_answer"], "Café!")
        self.assertNotIn("hidden", original)
        self.assertEqual(self.resume().stdout, result.stdout)
        self.assertEqual(self.pending.read_text(), original)
        self.assertEqual([r["record"]["clue_id"] for r in self.requests], ["z", "a"])

    def test_proven_failure_pauses_and_the_next_resume_retries(self) -> None:
        self.interrupt()
        for count in (None, False, 1):
            self.assertNotEqual(
                self.resume(failure="not_generated", token_count=count).returncode, 0
            )
        self.assertEqual(len(self.requests), 1)
        paused = self.resume(failure="not_generated", token_count=0)
        self.assertEqual(paused.returncode, 1)
        self.assertIn("paused", paused.stderr)
        self.assertEqual(len(self.requests), 1)
        failed = json.loads(self.pending.read_text())
        self.assertNotIn("score", failed)
        self.assertEqual(failed["proof"], json.loads(self.log.read_text()))

        self.responses.insert(0, {})
        self.assertEqual(
            self.launch("--verified", "--resume", self.run_id).returncode, 1
        )
        retry = self.requests[1]
        self.assertEqual(retry["record"]["retry_of"], self.pending.stem)
        self.assertNotEqual(retry["file"], self.pending)
        self.pending = retry["file"]
        paused = self.resume(failure="not_generated", token_count=0)
        self.assertIn("paused", paused.stderr)
        self.assertEqual(len(self.requests), 2)

        saved = self.pending.read_text()
        invalid = json.loads(saved)
        invalid["proof"]["token_count"] = False
        self.pending.write_text(json.dumps(invalid))
        self.assertEqual(
            self.launch("--verified", "--resume", self.run_id).returncode, 2
        )
        self.assertEqual(len(self.requests), 2)
        self.pending.write_text(saved)
        result = self.launch("--verified", "--resume", self.run_id)
        self.assertEqual(json.loads(result.stdout)["correct"], 1)
        self.assertEqual(self.requests[2]["record"]["retry_of"], self.pending.stem)
        self.assertEqual(
            self.launch("--verified", "--resume", self.run_id).stdout, result.stdout
        )
        self.assertEqual(len(self.requests), 4)

    def test_concurrency_outside_one_to_nine_is_refused(self) -> None:
        for value in ("0", "10"):
            result = self.launch("--verified", concurrency=value)
            self.assertEqual(result.returncode, 2)
            self.assertIn("1 to 9", result.stderr)
        self.assertEqual(self.requests, [])

    def test_default_concurrency_runs_every_clue(self) -> None:
        result = self.launch("--verified", concurrency=None)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["total"], 2)
        self.assertEqual(len(self.requests), 2)

    def test_generated_and_unknown_failures_consume_attempt(self) -> None:
        self.interrupt()
        self.responses[0] = {}
        self.assertEqual(self.resume(failure="generated", token_count=3).returncode, 1)
        first = json.loads(self.pending.read_text())
        self.assertEqual((first["score"], first["token_count"]), (0, 3))
        self.pending = self.requests[1]["file"]
        result = self.resume(failure="unknown", token_count=None)
        self.assertEqual(json.loads(result.stdout)["correct"], 0)
        last = json.loads(self.pending.read_text())
        self.assertEqual(last["generation_status"], "unknown")
        self.assertIsNone(last["token_count"])
        self.assertEqual(last["score"], 0)
        self.assertEqual(len(self.requests), 2)

    def test_snapshot_mismatch_preserves_pending_request(self) -> None:
        self.interrupt()
        original = self.pending.read_bytes()
        self.setup.write_text(json.dumps({**self.metadata, "gpu": "H200"}))
        self.assertEqual(self.resume(response=self.responses[0]).returncode, 2)
        self.setup.write_text(
            json.dumps({**self.metadata, "defaults": {"top_k": False}})
        )
        self.assertEqual(self.resume(response=self.responses[0]).returncode, 2)
        self.setup.write_text(json.dumps(self.metadata))
        frozen = self.frozen.read_text()
        self.frozen.write_text(frozen.replace("CAFE", "TEAS"))
        self.assertEqual(self.resume(response=self.responses[0]).returncode, 2)
        self.assertEqual(self.pending.read_bytes(), original)
        self.assertEqual(len(self.requests), 1)
        self.frozen.write_text(frozen)
        self.assertEqual(self.resume(response=self.responses.pop(0)).returncode, 0)

    def test_missing_or_conflicting_events_leave_request_pending(self) -> None:
        self.interrupt()
        original = self.pending.read_bytes()
        failure = {
            "request_id": self.pending.stem,
            "failure": "not_generated",
            "token_count": 0,
        }
        for events in (
            [{"request_id": "other"}],
            [failure, {"request_id": self.pending.stem, "response": self.responses[0]}],
        ):
            self.log.write_text("\n".join(map(json.dumps, events)))
            result = self.launch(
                "--verified", "--resume", self.run_id, "--gpu-log", str(self.log)
            )
            self.assertIn("GPU log", result.stderr)
            self.assertEqual(self.pending.read_bytes(), original)
        self.assertEqual(len(self.requests), 1)
