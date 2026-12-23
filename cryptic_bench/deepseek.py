import argparse
import json
import os
import re
from collections.abc import Callable
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from subprocess import CalledProcessError
from typing import Literal, cast
from urllib.parse import urlsplit

from . import copy, sample
from .run import MAX_CONCURRENCY, Paused, Result, Setup, proves_zero, run

MAX_TOKENS = 65536
POLICY = {
    "model": "DeepSeek-V4.1-Flash",
    "reasoning_effort": 75,
    "temperature": 1.0,
    "top_p": 0.95,
    "max_tokens": MAX_TOKENS,
}


class Deployment(Setup):
    engine_version: str
    sha256: dict[str, str] | Literal["unknown"]
    served_model: str
    defaults: dict[str, object] | Literal["unknown"]
    verified: bool


def nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def deployment(path: Path) -> Deployment:
    data = json.loads(path.read_text())
    fields = {
        "revision",
        "engine",
        "engine_version",
        "gpu",
        "quantization",
        "served_model",
    }
    if not isinstance(data, dict) or data.keys() != fields | POLICY.keys() | {
        "sha256",
        "defaults",
    }:
        raise ValueError
    hashes = data["sha256"]
    defaults = data["defaults"]
    if (
        not all(
            nonempty(data[field]) and not data[field].strip().startswith("<")
            for field in fields
        )
        or data["revision"].strip().lower() in {"latest", "main", "master", "unknown"}
        or data["engine_version"].strip().lower() in {"latest", "unknown"}
        or any(data[k] != v or isinstance(data[k], bool) for k, v in POLICY.items())
        or not isinstance(hashes, dict)
        or not hashes
        or not all(
            nonempty(k)
            and not k.startswith("<")
            and isinstance(v, str)
            and re.fullmatch("[0-9a-fA-F]{64}", v)
            for k, v in hashes.items()
        )
        or not isinstance(defaults, dict)
        or defaults.get("best_of", 1) != 1
        or defaults.keys()
        & (
            POLICY.keys()
            | {"max_completion_tokens", "tools", "messages", "n", "stream"}
        )
    ):
        raise ValueError
    data["verified"] = True
    return cast(Deployment, data)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("frozen", type=Path, nargs="?", metavar=copy.FROZEN)
    parser.add_argument("setup", type=Path, nargs="?", metavar=copy.SETUP)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verified", action="store_true")
    mode.add_argument("--api-only", action="store_true")
    parser.add_argument("--resume")
    parser.add_argument("--gpu-log", type=Path)
    parser.add_argument("--concurrency", type=int, default=8, metavar=copy.COUNT)
    args = parser.parse_args()
    if args.gpu_log and args.resume is None:
        parser.error(copy.INVALID_RESUME)
    if not 1 <= args.concurrency <= MAX_CONCURRENCY:
        parser.error(copy.INVALID_CONCURRENCY)
    if args.api_only:
        if args.setup is not None:
            parser.error(copy.API_USAGE)
        setup = cast(
            Deployment,
            {
                **POLICY,
                "served_model": POLICY["model"],
                "verified": False,
                "engine": "unknown",
                "engine_version": "unknown",
                "gpu": "unknown",
                "revision": "unknown",
                "quantization": "unknown",
                "sha256": "unknown",
                "defaults": "unknown",
            },
        )
    else:
        if args.setup is None:
            parser.error(copy.INVALID_SETUP)
        try:
            setup = deployment(args.setup)
        except (ValueError, OSError):
            parser.error(copy.INVALID_SETUP)

    month, clues = sample.select_clues(parser, args.frozen)
    try:
        submit = gpu_client(setup)
    except (ValueError, KeyError):
        parser.error(copy.INVALID_ENDPOINT)

    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    try:
        summary = run(
            root / "cryptic-bench",
            month,
            clues,
            setup,
            submit,
            resume=args.resume,
            recover=lambda rid: logged_result(args.gpu_log, rid),
            concurrency=args.concurrency,
        )
    except InvalidLog:
        parser.error(copy.INVALID_LOG)
    except Paused:
        parser.exit(1, copy.PAUSED + "\n")
    except (ValueError, TypeError, KeyError, AttributeError):
        parser.error(copy.INVALID_RESUME)
    except SubmissionError as exc:
        if args.api_only:
            parser.exit(
                1, json.dumps({"request_id": exc.request_id, "error": exc.error}) + "\n"
            )
        parser.exit(1, copy.INTERRUPTED + "\n")
    except (OSError, CalledProcessError):
        parser.exit(1, copy.LOCAL_ERROR + "\n")
    if args.api_only:
        print(json.dumps({**summary, "verified": False}))
    else:
        print(json.dumps(summary))


class SubmissionError(Exception):
    def __init__(self, request_id: str, error: str):
        self.request_id = request_id
        self.error = error


def gpu_client(setup: Deployment) -> Callable[[str, list[dict[str, str]]], Result]:
    base = urlsplit(os.environ["OPENAI_COMPATIBLE_API_BASE"])
    key = os.environ["OPENAI_COMPATIBLE_API_KEY"].strip()
    if (
        not key
        or not base.hostname
        or base.username is not None
        or base.query
        or base.fragment
    ):
        raise ValueError
    connection = {"http": HTTPConnection, "https": HTTPSConnection}[base.scheme]
    host, port = base.hostname, base.port

    def submit(request_id: str, messages: list[dict[str, str]]) -> Result:
        body = json.dumps(
            {
                "model": setup["served_model"],
                "messages": messages,
                "reasoning_effort": "high",
                "temperature": setup["temperature"],
                "top_p": setup["top_p"],
                "max_tokens": setup["max_tokens"],
            }
        )
        client = connection(host, port, timeout=None)
        try:
            client.request(
                "POST",
                base.path.rstrip("/") + "/chat/completions",
                body,
                {
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                    "X-Request-Id": request_id,
                },
            )
            response = client.getresponse()
            if response.status != 200:
                raise SubmissionError(request_id, f"HTTP {response.status}")
            return completion(json.loads(response.read()))
        except (
            HTTPException,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ) as exc:
            raise SubmissionError(request_id, type(exc).__name__) from exc
        finally:
            client.close()

    return submit


class InvalidLog(Exception):
    pass


def logged_result(path: Path | None, request_id: str) -> Result:
    if path is None:
        raise InvalidLog
    try:
        with path.open() as stream:
            events = (json.loads(line) for line in stream if line.strip())
            (event,) = (e for e in events if e["request_id"] == request_id)
        if event.keys() == {"request_id", "response"}:
            return completion(event["response"])
        if event.keys() != {"request_id", "failure", "token_count"}:
            raise InvalidLog
        status, count = event["failure"], event["token_count"]
        if proves_zero(request_id, event):
            return Result(None, 0, "error", status, "gpu_failure", proof=event)
        if (status == "unknown" and count is None) or (
            status == "generated"
            and (count is None or (type(count) is int and 0 < count <= MAX_TOKENS))
        ):
            return Result(None, count, "error", status, "gpu_failure")
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        raise InvalidLog from exc
    raise InvalidLog


def completion(data: dict) -> Result:
    (choice,) = data["choices"]
    message = choice["message"]
    answer = message.get("content")
    reason = choice["finish_reason"]
    tokens = (data.get("usage") or {}).get("completion_tokens")
    if tokens is not None and (type(tokens) is not int or not 0 < tokens <= MAX_TOKENS):
        raise ValueError
    if answer is not None and not isinstance(answer, str):
        raise ValueError
    if message.get("refusal") or reason == "content_filter":
        reason = "refusal"
    if reason not in ("stop", "length", "refusal", "error"):
        raise ValueError
    status = (
        "generated"
        if tokens
        or answer
        or message.get("reasoning_content")
        or message.get("reasoning")
        else "unknown"
    )
    return Result(answer, tokens, reason, status)


if __name__ == "__main__":
    main()
