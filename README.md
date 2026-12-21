# Cryptic Bench

Cryptic Bench will compare how often language models solve cryptic crossword clues correctly.

Each month, every model will receive the same set of clues. The benchmark will report the percentage of clues each model solves correctly.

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

## Review clue eligibility

If collection stops for a missing answer or length, compare the standard and accessible Guardian pages.
If the saved page contains all entries, send the problem to review with this command.

```sh
python3 -m cryptic_bench.collect --month YYYY-MM --checked-page "$url" "$file"
```

This option permits missing answers and lengths on that page only.
After collection ends, run the review.

```sh
python3 -m cryptic_bench.review --month YYYY-MM
```

Open the private file `review.json` beside `collection.json`.
Under `items`, each key contains the standard URL and the lead entry ID.
The `accessible` field links to the accessible page.

1. Read each clue, including clues without flags. Look for references, split answers and special instructions.
2. Check the entries in Guardian order. Compare the full answer and each word length with both pages.
   For answers without word separators, the script checks the total and each entry length. You must check the word boundaries.
3. For extraction errors, edit `corrections` by entry ID. For example, use `{"1-across":{"clue":"Cold (3,5)","solution":"ICECREAM","length":8}}`.
4. For a standalone clue, set `decision` to `keep`. Keep independent clues that other clues reference.
5. For a dependency or a confirmed source error, set `decision` to `exclude` and give a `reason`.
6. Save the file and run the review again. Edit only `decision`, `reason` and `corrections`. A change to the collected entries or instructions resets the affected decisions and corrections.

Exit code 1 means that `pending` lists unresolved clues. Exit code 0 means that review is complete.
Inspect `clues` and `exclusions`. Only the lead clue counts for a split answer.
For identical clues and lengths, the earliest copy counts. If answers conflict, the review excludes all copies.
