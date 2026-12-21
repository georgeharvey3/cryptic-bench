import unittest

from cryptic_bench.collection import Collection
from cryptic_bench.review import review
from tests.test_collection import BASE, ENTRY


def month(*entries, instructions=None):
    return Collection(
        "2026-04",
        coverage_complete=True,
        puzzles={
            BASE + "1": {
                "result": "collected",
                "published": "2026-04-01",
                "instructions": instructions,
                "entries": list(entries),
            },
            BASE + "100": {"result": "outside_month", "published": "2026-03-31"},
        },
    )


LEAD = BASE + "1#1-across"


class ReviewTest(unittest.TestCase):
    def test_operator_reviews_every_clue_and_excludes_only_dependencies(self):
        data = month(
            ENTRY,
            dict(ENTRY, id="2-down", group=[], clue="See 1 across (8)"),
            dict(ENTRY, id="3-down", group=[], clue="Around grid (8)"),
            instructions="Read the perimeter",
        )
        first = review(data)
        self.assertEqual(len(first["pending"]), 3)
        items = first["items"]
        self.assertEqual(items[LEAD]["flags"], ["instructions"])
        self.assertIn("reference", items[BASE + "1#2-down"]["flags"])
        items[LEAD]["decision"] = "keep"
        items[BASE + "1#2-down"].update(decision="exclude", reason="needs_answer")
        items[BASE + "1#3-down"].update(decision="exclude", reason="needs_grid")
        result = review(data, items)
        self.assertFalse(result["pending"])
        self.assertEqual([c["clue_id"] for c in result["clues"]], [LEAD])
        self.assertEqual(
            result["exclusions"],
            [
                {
                    "url": BASE + "1",
                    "number": 2,
                    "direction": "down",
                    "reason": "needs_answer",
                },
                {
                    "url": BASE + "1",
                    "number": 3,
                    "direction": "down",
                    "reason": "needs_grid",
                },
            ],
        )

    def test_split_uses_guardian_order_and_checks_parts_even_when_total_matches(self):
        group = ["1-across", "2-down"]
        data = month(
            dict(
                ENTRY,
                group=group,
                id="2-down",
                clue="See 1",
                solution="CREAM",
                length=4,
            ),
            dict(ENTRY, group=group, solution="ICE", length=4),
        )
        items = review(data)["items"]
        self.assertEqual(list(items), [LEAD])
        item = items[LEAD]
        self.assertIn("split", item["flags"])
        self.assertIn("entry_length", item["flags"])
        self.assertEqual(
            item["accessible"], BASE.replace("/cryptic/", "/accessible/cryptic/") + "1"
        )
        item["decision"] = "keep"
        self.assertEqual(review(data, items)["pending"], [LEAD])
        item["corrections"] = {"1-across": {"length": 3}, "2-down": {"length": 5}}
        result = review(data, items)
        self.assertEqual(
            result["clues"],
            [
                {
                    "clue_id": LEAD,
                    "text": "Cold & sweet",
                    "lengths": "(3-5)",
                    "answer": "ICECREAM",
                }
            ],
        )
        self.assertEqual(
            result["exclusions"],
            [
                {
                    "url": BASE + "1",
                    "number": 2,
                    "direction": "down",
                    "reason": "split_part",
                }
            ],
        )

    def test_source_errors_block_only_affected_clues_until_corrected_or_excluded(self):
        cases: list[dict[str, object]] = [
            {"solution": None},
            {"length": None},
            {"clue": "Cold (3,4)"},
            {"clue": "Cold"},
            {"clue": "Cold (0,8)"},
            {"solution": "ICE CREAM", "clue": "Cold (4,4)"},
        ]
        for bad in cases:
            with self.subTest(bad=bad):
                data = month(
                    ENTRY | bad, dict(ENTRY, id="2-down", group=[], clue="Other (8)")
                )
                items = review(data)["items"]
                for item in items.values():
                    item["decision"] = "keep"
                self.assertEqual(review(data, items)["pending"], [LEAD])
                items[LEAD].update(decision="exclude", reason="source_error")
                result = review(data, items)
                self.assertFalse(result["pending"])
                self.assertEqual(len(result["clues"]), 1)
                self.assertEqual(result["exclusions"][0]["reason"], "source_error")
                items[LEAD].update(
                    decision="keep",
                    corrections={
                        "1-across": {
                            "solution": "ICECREAM",
                            "length": 8,
                            "clue": "Cold (3, 5)",
                        }
                    },
                )
                self.assertEqual(len(review(data, items)["clues"]), 2)

    def test_monthly_duplicates_compare_text_and_lengths_in_date_order(self):
        data = month(
            ENTRY,
            dict(ENTRY, id="2-down", group=[], clue="Other (3-5)"),
            dict(ENTRY, id="3-down", group=[], clue="Cold & sweet (8)"),
        )
        later = dict(
            data.puzzles[BASE + "1"],
            published="2026-04-03",
            entries=[
                dict(ENTRY, clue="  Cold  &\n sweet (3 - 5) ", solution="icecream")
            ],
        )
        data.puzzles = {BASE + "3": later, **data.puzzles}
        items = review(data)["items"]
        for item in items.values():
            item["decision"] = "keep"
        result = review(data, items)
        self.assertEqual(len(result["clues"]), 3)
        self.assertEqual(result["clues"][0]["clue_id"], LEAD)
        self.assertEqual(
            result["exclusions"],
            [
                {
                    "url": BASE + "3",
                    "number": 1,
                    "direction": "across",
                    "reason": "duplicate",
                }
            ],
        )
        data.puzzles[BASE + "2"] = dict(
            later, published="2026-04-02", entries=[dict(ENTRY, solution="NOTCREAM")]
        )
        items = review(data, items)["items"]
        items[BASE + "2#1-across"]["decision"] = "keep"
        result = review(data, items)
        self.assertEqual(len(result["clues"]), 2)
        self.assertEqual(
            [x["reason"] for x in result["exclusions"]], ["conflicting_answers"] * 3
        )

    def test_review_reopens_changed_sources_and_flags_bare_numbers(self):
        data = month(dict(ENTRY, clue="Try 12 again (8)"))
        items = review(data)["items"]
        self.assertIn("reference", items[LEAD]["flags"])
        items[LEAD].update(decision="keep", corrections={"1-across": {"length": 8}})
        data.puzzles[BASE + "1"]["instructions"] = "Use grid"
        updated = review(data, items)
        self.assertEqual(updated["pending"], [LEAD])
        self.assertEqual(updated["items"][LEAD]["corrections"], {})
        data.gaps["missing"] = "missing_page"
        with self.assertRaises(ValueError):
            review(data, items)

    def test_private_review_file_resumes_decisions(self):
        import json
        from dataclasses import asdict
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from cryptic_bench.review import review_month

        with TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "collection.json").write_text(json.dumps(asdict(month(ENTRY))))
            self.assertEqual(review_month(directory)["pending"], 1)
            path = directory / "review.json"
            data = json.loads(path.read_text())
            data["items"][LEAD]["decision"] = "keep"
            path.write_text(json.dumps(data))
            self.assertEqual(
                review_month(directory), {"pending": 0, "clues": 1, "exclusions": 0}
            )
            self.assertEqual(
                json.loads(path.read_text())["clues"][0]["answer"], "ICECREAM"
            )

    def test_invalid_corrections_cannot_silently_keep_original_answer(self):
        data = month(ENTRY)
        items = review(data)["items"]
        for changes in [
            {"9-down": {"solution": "NOTCREAM"}},
            {"1-across": {"answer": "NOTCREAM"}},
            {"1-across": {"clue": None}},
            [],
        ]:
            with self.subTest(changes=changes):
                items[LEAD].update(decision="keep", corrections=changes)
                with self.assertRaises(ValueError):
                    review(data, items)

    def test_split_preserves_known_word_boundaries_inside_entries(self):
        group = ["1-across", "2-down"]
        data = month(
            dict(ENTRY, group=group, clue="Treat (3,5,4)", solution="ICE CREAM"),
            dict(
                ENTRY, group=group, id="2-down", clue="See 1", solution="CONE", length=4
            ),
        )
        items = review(data)["items"]
        items[LEAD]["decision"] = "keep"
        self.assertEqual(review(data, items)["pending"], [])
        self.assertEqual(review(data, items)["clues"][0]["answer"], "ICECREAMCONE")
        items[LEAD]["corrections"] = {"1-across": {"clue": "Treat (4,4,4)"}}
        self.assertEqual(review(data, items)["pending"], [LEAD])
