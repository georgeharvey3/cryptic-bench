# Cryptic Bench

Cryptic Bench will compare how often language models solve cryptic crossword clues correctly.

Each month, every model will receive the same set of clues. The benchmark will report the percentage of clues each model solves correctly.

## Monthly reports

<!-- monthly reports -->

## Collect the previous month

Use Python 3.12 with the Europe/London time zone data. Run this command from the repository root.

```sh
python3 -m cryptic_bench.collect
```

The collector reads the Guardian standard Cryptic archive across both month boundaries.
The original publication date in Europe/London determines the month.
The collector ignores gaps in puzzle numbers.

The private record is at `~/.local/share/cryptic-bench/YYYY-MM/collection.json`.
If you set `XDG_DATA_HOME`, it replaces `~/.local/share`.
The record contains the archive links, puzzle results, entries, clues, answers, lengths and operator decisions.

Keep this directory and saved HTML outside Git.

### Resume collection

Exit code 1 indicates a pause. The command shows unresolved URLs and dates in `gaps`.

To retry a failed request, run the command again.
To resume an existing month later, add `--month YYYY-MM`.

To import a saved page without network access, use its full URL and local file path.
Repeat `--import-page` for each archive or puzzle page.

```sh
python3 -m cryptic_bench.collect --offline --import-page "$url" "$file"
```

For each missing weekday, look for the puzzle in the Guardian archive.
If you find it, import the saved puzzle or the corrected archive page.
If you confirm that no puzzle appeared, record the date and reason.
Use `YYYY-MM-DD` for the date.

```sh
python3 -m cryptic_bench.collect --offline --no-puzzle "$date" "$reason"
```

A reason cannot clear a failed request or an incomplete puzzle.
Exit code 0 means that the collection is ready for clue review.
The approval step must call `Collection.require_complete()` to reject unresolved gaps.

### Run the tests

```sh
python3 -m unittest
```

The tests use synthetic pages and make no Guardian requests.

## Run the offline sample

From the repository root, run the sample with Python 3.12 and Git.

```sh
python3 -m cryptic_bench.sample
```

The simulated GPU returns fixed answers for four synthetic clues.
The command prints a new run ID and the score of 2 out of 4 (50%).
Each run has a private directory at `~/.local/share/cryptic-bench/runs/<run_id>/`.
If you set `XDG_DATA_HOME`, it replaces `~/.local/share`.

The file `snapshot.json` contains the frozen clues, answers, prompts, Git revision and setup.
The directory `requests/` contains one JSON file per request.
Keep both outside Git.

## Publish a monthly report

From the repository root, supply one private run directory per model for the same frozen monthly set.

```sh
python3 -m cryptic_bench.report "$run_directory"
```

The command reads the run snapshot and request history locally.
It writes `reports/YYYY-MM.md` and adds a link under [Monthly reports](#monthly-reports).
After a run resumes, repeat the command with all model directories for that month.
The command replaces the entire monthly report.
Review the report and README before you commit them.
