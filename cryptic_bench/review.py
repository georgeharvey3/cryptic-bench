import argparse
import json
import re
from collections.abc import Iterator
from dataclasses import asdict
from datetime import date
from itertools import accumulate
from pathlib import Path
from typing import Any

from . import copy
from .collect import data_root
from .collection import Collection
from .run import Clue, letters, save

REFERENCE = re.compile(
    r"\b[0-9]+(?:across|down|a|d)?\b|\b(?:another clue|other answers?)\b", re.IGNORECASE
)

Record = dict[str, Any]


def exclusion(key: str, reason: str) -> Record:
    url, entry = key.rsplit("#", 1)
    number, direction = entry.split("-")
    return {"url": url, "number": int(number), "direction": direction, "reason": reason}


def groups(entries: list[Record]) -> Iterator[list[Record]]:
    by_id = {entry["id"]: entry for entry in entries}
    membership: dict[str, list[str]] = {}
    for entry in entries:
        group = entry.get("group", [])
        if len(group) < 2:
            continue
        if entry["id"] not in group or len(set(group)) != len(group):
            raise ValueError(group)
        for member in group:
            if membership.setdefault(member, group) != group:
                raise ValueError(group)
    for key in by_id:
        order = membership.get(key, [key])
        if order[0] == key:
            yield [by_id[member] for member in order]


ENUMERATION = re.compile(r"\(\s*[1-9]\d*(?:\s*[,-]\s*[1-9]\d*)*\s*\)$")


def valid_lengths(parts: list[str], lengths: str) -> bool:
    counts = [int(n) for n in re.findall(r"\d+", lengths)]
    if not counts:
        return False
    boundaries = set(accumulate(counts))
    offset = 0
    for part in parts:
        words = re.split(r"[\s-]+", part)
        end = offset + len(letters(part))
        if len(words) > 1:
            # A grid entry may start or end in the middle of a word.
            breaks = set(
                accumulate((len(letters(w)) for w in words[:-1]), initial=offset)
            )
            if breaks - {offset} != {n for n in boundaries if offset < n < end}:
                return False
        offset = end
    return offset == sum(counts)


def corrected_entries(entries: list[Record], corrections: Record) -> list[Record]:
    if not isinstance(corrections, dict) or corrections.keys() - {
        e["id"] for e in entries
    }:
        raise ValueError("corrections")
    for key, changes in corrections.items():
        if not isinstance(changes, dict) or changes.keys() - {
            "clue",
            "sources",
            "solution",
            "length",
        }:
            raise ValueError(key)
        for field, value in changes.items():
            if field == "sources":
                if not isinstance(value, list) or not all(
                    isinstance(url, str) for url in value
                ):
                    raise ValueError(key, field)
            elif field == "length":
                if type(value) is not int or value <= 0:
                    raise ValueError(key, field)
            elif not isinstance(value, str) or not value.strip():
                raise ValueError(key, field)
    return [entry | corrections.get(entry["id"], {}) for entry in entries]


def inspect_group(url: str, source: Record, old: Record) -> Record:
    if old.get("source") != source:
        old = {}
    corrections = old.get("corrections", {})
    entries = corrected_entries(source["entries"], corrections)
    flags = []
    if source["instructions"]:
        flags.append("instructions")
    if len(entries) > 1:
        flags.append("split")
    text = entries[0]["clue"].strip()
    lengths = ""
    if match := ENUMERATION.search(text):
        lengths = re.sub(r"\s+", "", match.group())
        text = text[: match.start()].strip()
    if REFERENCE.search(text):
        flags.append("reference")
    parts = []
    for entry in entries:
        part = entry.get("solution")
        part = part.strip() if isinstance(part, str) else ""
        if (
            type(entry.get("length")) is not int
            or not letters(part)
            or len(letters(part)) != entry.get("length")
        ):
            flags.append("entry_length")
        parts.append(part)
    if not text or not valid_lengths(parts, lengths):
        flags.append("word_lengths")
    return {
        "source": source,
        "accessible": url.replace("/cryptic/", "/accessible/cryptic/"),
        "flags": flags,
        "text": text,
        "lengths": lengths,
        "answer": re.sub(r"[\s-]+", "", "".join(parts)) if len(parts) > 1 else parts[0],
        "corrections": corrections,
        "applied_corrections": corrections,
        "decision": old.get("decision", ""),
        "reason": old.get("reason", "").strip(),
    }


def deduplicate(candidates: list[Clue], exclusions: list[Record]) -> list[Record]:
    copies: dict[tuple[str, str], list[Clue]] = {}
    for clue in candidates:
        key = (" ".join(clue.text.split()), clue.lengths)
        copies.setdefault(key, []).append(clue)

    retained = []
    for group in copies.values():
        if len({letters(c.answer) for c in group}) > 1:
            exclusions.extend(
                exclusion(c.clue_id, "conflicting_answers") for c in group
            )
        else:
            retained.append(asdict(group[0]))
            exclusions.extend(exclusion(c.clue_id, "duplicate") for c in group[1:])
    return retained


def review(collection: Collection, previous: dict[str, Record] | None = None) -> Record:
    collection.require_complete()
    items: dict[str, Record] = {}
    pending = []
    exclusions = []
    clues = []
    for url, puzzle in sorted(
        collection.puzzles.items(), key=lambda pair: pair[1]["published"]
    ):
        if puzzle["result"] != "collected":
            continue
        for entries in groups(puzzle["entries"]):
            key = url + "#" + entries[0]["id"]
            for part in entries[1:]:
                exclusions.append(exclusion(url + "#" + part["id"], "split_part"))
            source = {"entries": entries, "instructions": puzzle.get("instructions")}
            item = inspect_group(url, source, (previous or {}).get(key, {}))
            items[key] = item
            if item["decision"] == "exclude" and item["reason"]:
                exclusions.append(exclusion(key, item["reason"]))
            elif item["decision"] == "keep" and not {
                "entry_length",
                "word_lengths",
            }.intersection(item["flags"]):
                clues.append(Clue(key, item["text"], item["lengths"], item["answer"]))
            else:
                pending.append(key)
    return {
        "items": items,
        "pending": pending,
        "clues": deduplicate(clues, exclusions),
        "exclusions": exclusions,
    }


def review_month(directory: Path) -> dict[str, int]:
    collection = Collection(**json.loads((directory / "collection.json").read_text()))
    path = directory / "review.json"
    previous = json.loads(path.read_text())["items"] if path.exists() else {}
    for item in previous.values():
        if item.get("applied_corrections", {}) != item.get("corrections", {}):
            item.update(decision="", reason="")
    result = review(collection, previous)
    save(path, result)
    return {key: len(result[key]) for key in ("pending", "clues", "exclusions")}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month", required=True, metavar=copy.MONTH)
    args = parser.parse_args()
    try:
        month = date.fromisoformat(args.month + "-01").strftime("%Y-%m")
        counts = review_month(data_root() / month)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(counts))
    return 1 if counts["pending"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
