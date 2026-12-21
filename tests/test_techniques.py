import unittest

from cryptic_bench.techniques import code_checks


class CodeChecksTest(unittest.TestCase):
    def test_hidden_word(self):
        self.assertEqual(
            code_checks("Autobiography shows charm", "OBI"), {"hidden word"}
        )
        self.assertEqual(code_checks("Best comedian with shaved head", "CREAM"), set())

    def test_reversed_hidden_word(self):
        self.assertEqual(
            code_checks("Some animals returned in Liberia", "AIRE"),
            {"hidden word", "reversal"},
        )
        self.assertEqual(code_checks("Fish arrive in bays?", "GARLAND"), set())

    def test_anagram(self):
        self.assertEqual(
            code_checks("Annual ritual rearranging ten car seats", "SECRET SANTA"),
            {"anagram"},
        )
        self.assertEqual(code_checks("Hurry around in small van", "SCAMPER"), set())

    def test_initial_letters(self):
        self.assertEqual(
            code_checks("Leaders of the old music bands perform", "TOMB"),
            {"initial letters"},
        )
        self.assertEqual(code_checks("Italian city's irrational appeal", "PISA"), set())

    def test_alternate_letters(self):
        self.assertEqual(
            code_checks("Regularly trade bout for fish", "RDBU"),
            {"alternate letters"},
        )
        self.assertEqual(
            code_checks("Very misplaced article on end", "OVERTAKE"), set()
        )

    def test_answer_written_in_the_clue_is_not_a_technique(self):
        self.assertEqual(code_checks("Cat or dog", "CAT"), set())


PARAGRAPHS = """<p><strong>Across</strong><br />
<span>6. <u>Best</u> comedian with shaved head (5)</span><br />
<span><strong>CREAM</strong> </span>: &#8220;scream&#8221; <em>minus its 1st letter</em>.</p>
<p><span>11. Autobiography shows <u>charm</u> (3)</span><br />
<span><strong>OBI</strong> </span>: <em>Hidden in</em> &#8220;Autobiography&#8221;.<br />
Defn: amulet, made of bone.</p>
<p><span>16. Fish arrive in <u>bays</u>? (7)</span><br />
<span><strong>GARLAND</strong> </span>: GAR (a fish) + LAND (to arrive).</p>
<p><span>19. Laboured like some circus performers? (7)</span><br />
<strong>STILTED</strong> : Double defn: speech; stilt walkers.</p>
<p>22. Shocking material (5)<br /><strong>SATIN</strong> : I like the surface.</p>
<p>A lovely puzzle, with a fine anagram at 1ac. Answer: Garland.</p>"""

TABLE = """<table>
<tr><td>1</td><td>SECRET SANTA</td><td><em>Annual ritual</em> rearranging ten car seats around</td></tr>
<tr><td></td><td></td><td>(TEN CAR SEATS)*</td></tr>
<tr><td>4</td><td>RANKLE</td><td>RANK (fester) around LE &amp; maybe reversed</td></tr>
<tr><td>9</td><td>PISA</td><td>Sounds like &#8220;pizza&#8221;</td></tr>
</table>"""


def clue(number, text, answer, direction="across"):
    from cryptic_bench.run import Clue

    url = "https://www.theguardian.com/crosswords/cryptic/30127"
    return Clue(f"{url}#{number}-{direction}", text, "(5)", answer)


class ParsePostTest(unittest.TestCase):
    def test_paragraph_post(self):
        from cryptic_bench.techniques import parse_post

        clues = [
            clue(6, "Best comedian with shaved head", "CREAM"),
            clue(11, "Autobiography shows charm", "OBI"),
            clue(16, "Fish arrive in bays?", "GARLAND"),
            clue(19, "Laboured like some circus performers?", "STILTED"),
            clue(22, "Shocking material", "SATIN"),
            clue(3, "Not blogged", "ABSENT", "down"),
        ]
        parsed = parse_post(PARAGRAPHS, clues)
        self.assertEqual(
            parsed,
            {
                clues[0].clue_id: {"deletion"},
                clues[1].clue_id: {"hidden word"},
                clues[2].clue_id: {"charade"},
                clues[3].clue_id: {"double definition"},
            },
        )

    def test_table_post_ignores_clue_text(self):
        from cryptic_bench.techniques import parse_post

        clues = [
            clue(1, "Annual ritual rearranging ten car seats around", "SECRETSANTA"),
            clue(4, "In the end scar beside joint is to fester", "RANKLE"),
            clue(9, "Italian city's irrational appeal", "PISA"),
        ]
        parsed = parse_post(TABLE, clues)
        self.assertEqual(
            parsed,
            {
                clues[0].clue_id: {"anagram"},
                clues[1].clue_id: {"container", "reversal"},
                clues[2].clue_id: {"homophone"},
            },
        )

    def test_table_with_cell_paragraphs_and_spaced_clue(self):
        from cryptic_bench.techniques import parse_post

        page = """<table><tbody>
<tr><td colspan="3">ACROSS</td></tr>
<tr><td><span>21</span></td><td><span>STOLE</span></td>
<td><div><span>Crept stealthily </span>, alone, without it (5)</div></td></tr>
<tr><td colspan="2"></td><td><p>SOLE (&quot;alone&quot;) holding T(utankhamen)</p>
<p><em>A note on half-hidden meanings.</em></p></td></tr>
<tr><td><span>22</span></td><td><span>ASIA</span></td><td><div>Inane (4)</div></td></tr>
</tbody></table>"""
        clues = [clue(21, "Crept stealthily, alone, without it", "STOLE")]
        self.assertEqual(parse_post(page, clues), {clues[0].clue_id: {"container"}})


GUARDIAN = "https://www.theguardian.com/crosswords/cryptic/"
ROBOTS = "User-agent: *\nCrawl-delay: 20\nDisallow: /wp-admin/\n"


def answer(i):
    return "Q" + chr(65 + i // 26) + chr(65 + i % 26) + "Z"


def month(root, clues):
    import json

    directory = root / "2026-11"
    directory.mkdir(mode=0o700)
    frozen = {"month": "2026-11", "approved": True, "clues": clues}
    (directory / "frozen.json").write_text(json.dumps(frozen))
    return directory


class Labeller:
    model = "claude-opus-5-5"

    def __init__(self):
        self.calls = []

    def __call__(self, clue):
        self.calls.append(clue.clue_id)
        return {"charade"} if clue.answer[1] == "A" else {"container"}


class AssignMonthTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def fetcher(self, pages):
        self.fetched = []

        def fetch(url):
            self.fetched.append(url)
            if url not in pages:
                raise OSError(url)
            return pages[url]

        return fetch

    def test_sources_flags_calibration_and_review(self):
        import json

        from cryptic_bench.techniques import ROBOTS_URL, assign_month, search_url

        rows = "".join(
            f"<tr><td>{i}</td><td>{answer(i)}</td><td>A + B</td></tr>"
            for i in range(100)
        )
        rows += "<tr><td>101</td><td>OBI</td><td>Contained in autobiography</td></tr>"
        posts = [
            {
                "title": {"rendered": "Guardian Prize 30,100"},
                "link": "x",
                "content": {"rendered": ""},
            },
            {
                "title": {"rendered": "Guardian Cryptic crossword No 30,100 by Paul"},
                "link": "https://fifteensquared.net/30100",
                "content": {"rendered": f"<table>{rows}</table>"},
            },
        ]
        clues = [
            {
                "clue_id": f"{GUARDIAN}30100#{i}-across",
                "text": f"Clue {i}",
                "lengths": "(4)",
                "answer": answer(i),
            }
            for i in range(100)
        ]
        hidden = f"{GUARDIAN}30100#101-across"
        unblogged = f"{GUARDIAN}30101#1-down"
        clues += [
            {
                "clue_id": hidden,
                "text": "Autobiography shows charm",
                "lengths": "(3)",
                "answer": "OBI",
            },
            {
                "clue_id": unblogged,
                "text": "Tin can",
                "lengths": "(4)",
                "answer": "QBAZ",
            },
        ]
        directory = month(self.root, clues)
        pages = {
            ROBOTS_URL: ROBOTS,
            search_url("30100"): json.dumps(posts),
            search_url("30101"): "[]",
        }
        labeller = Labeller()
        waits = []
        counts = assign_month(
            directory, self.fetcher(pages), labeller, wait=waits.append
        )

        self.assertEqual(counts, {"clues": 102, "pending": 0, "flagged": 1})
        self.assertEqual(waits, [20, 20])
        saved = json.loads((directory / "techniques.json").read_text())
        items = saved["items"]
        self.assertEqual(saved["labeller"], "claude-opus-5-5")
        self.assertEqual(
            items[hidden]["sources"],
            {"code": ["hidden word"], "fifteensquared": ["container"]},
        )
        self.assertEqual(
            items[hidden]["techniques"],
            {"container": ["fifteensquared"], "hidden word": ["code"]},
        )
        self.assertEqual(saved["flagged"], [hidden])
        self.assertEqual(items[unblogged]["sources"], {"labeller": ["container"]})
        self.assertEqual(
            items[clues[0]["clue_id"]]["sources"], {"fifteensquared": ["charade"]}
        )

        calibration = json.loads((self.root / "labeller-calibration.json").read_text())
        record = calibration["claude-opus-5-5"]
        self.assertEqual(len(record["clues"]), 100)
        self.assertEqual(record["agreement"]["charade"], 0.26)
        self.assertEqual(record["agreement"]["anagram"], 1.0)
        self.assertEqual(len(labeller.calls), 101)

        items[hidden]["override"] = ["hidden word"]
        (directory / "techniques.json").write_text(json.dumps(saved))
        misses = {ROBOTS_URL: ROBOTS, search_url("30101"): "[]"}
        counts = assign_month(
            directory, self.fetcher(misses), labeller, wait=waits.append
        )
        self.assertEqual(counts, {"clues": 102, "pending": 0, "flagged": 0})
        self.assertEqual(self.fetched, [ROBOTS_URL, search_url("30101")])
        self.assertEqual(len(labeller.calls), 101)
        saved = json.loads((directory / "techniques.json").read_text())
        self.assertEqual(
            saved["items"][hidden]["techniques"], {"hidden word": ["operator"]}
        )

    def test_robots_disallow_and_no_labeller_leave_clues_pending(self):
        import json

        from cryptic_bench.techniques import ROBOTS_URL, assign_month

        directory = month(
            self.root,
            [
                {
                    "clue_id": f"{GUARDIAN}30100#1-across",
                    "text": "Shocking material",
                    "lengths": "(5)",
                    "answer": "SATIN",
                }
            ],
        )
        pages = {ROBOTS_URL: "User-agent: *\nDisallow: /\n"}
        counts = assign_month(directory, self.fetcher(pages), None, wait=print)
        self.assertEqual(counts, {"clues": 1, "pending": 1, "flagged": 0})
        self.assertEqual(self.fetched, [ROBOTS_URL])
        self.assertFalse((directory / "fifteensquared").exists())
        saved = json.loads((directory / "techniques.json").read_text())
        self.assertEqual(saved["pending"], [f"{GUARDIAN}30100#1-across"])
