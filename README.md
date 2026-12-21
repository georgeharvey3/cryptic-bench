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
3. For extraction errors, edit `corrections` by entry ID. For example, use `{"1-across":{"clue":"Cold (3,5)","solution":"ICECREAM","length":8,"sources":["https://www.theguardian.com/crosswords/cryptic/1"]}}`.
4. For a standalone clue, set `decision` to `keep`. Keep independent clues that other clues reference.
5. For a dependency or a confirmed source error, set `decision` to `exclude` and give a `reason`.
6. Save the file and run the review again. Edit only `decision`, `reason` and `corrections`. A change to the collected entries or instructions resets the affected decisions and corrections.

Exit code 1 means that `pending` lists unresolved clues. Exit code 0 means that review is complete.
Inspect `clues` and `exclusions`. Only the lead clue counts for a split answer.
For identical clues and lengths, the earliest copy counts. If answers conflict, the review excludes all copies.

## Freeze the monthly set

Before the first attempt, list the puzzle pages, special instructions and the link to correction notices.

```sh
python3 -m cryptic_bench.freeze --month YYYY-MM --preview
```

Open each puzzle page again. Read the special instructions and the
[Guardian correction notices](https://www.theguardian.com/theguardian/series/corrections-and-clarifications).
Compare them with the entries and instructions in `review.json`.

For each correction, edit the entry under `corrections`. List all page and notice URLs in `sources`.
Run the review again. A change to a correction clears the decision for that clue.
Repeat the eligibility and answer checks for each affected clue. Record each decision and run the review again.

Inspect the final clue order, answers and exclusions. To approve them, run this command.

```sh
python3 -m cryptic_bench.freeze --month YYYY-MM --approve
```

Collection gaps, pending decisions, stale review data and missing correction links block approval.
The command creates `frozen.json` beside `review.json` once. Use this file for every model.
To run the offline sample on this set, use the following command. The simulated GPU repeats its four responses.

```sh
python3 -m cryptic_bench.sample /private/frozen.json
```

After approval, use the lead clue ID and the source URL to record each later correction.

```sh
python3 -m cryptic_bench.freeze --month YYYY-MM --late-correction "$clue_id" "$url" "$correction"
```

The command appends a record to `late-corrections.jsonl`. The frozen set and answer key stay unchanged.

## Test DeepSeek with API access only

Export `OPENAI_COMPATIBLE_API_BASE` and `OPENAI_COMPATIBLE_API_KEY` from your trusted local file.
Run this command to send the four synthetic sample clues to the live deployment.

```sh
. ./.env
python3 -m cryptic_bench.deepseek --api-only
```

To test an approved set, append the path to its frozen JSON file.
Omit the setup file. The command requests `DeepSeek-V4.1-Flash` with the benchmark settings.
The snapshot records unavailable deployment details as `unknown`.
The snapshot and summary mark the run with `"verified": false`.
Use these results only for system tests.
If a request fails, the command prints its ID and the HTTP status or error type.

## Run DeepSeek on the GPU

Use the existing unmetered GPU. Keep both input files outside Git.
Use a clean checkout so the Git revision identifies the benchmark code.

1. Use the private `frozen.json` file from the approval step.
2. Verify the deployment against the GPU and the model files. Replace each placeholder in this setup file.

   ```json
   {
     "model": "DeepSeek-V4.1-Flash",
     "served_model": "<deployment ID>",
     "revision": "<exact model revision>",
     "sha256": {"<model file>": "<64 hexadecimal digits>"},
     "engine": "<engine name>",
     "engine_version": "<exact version>",
     "gpu": "<GPU type>",
     "quantization": "<format>",
     "reasoning_effort": 75,
     "temperature": 1.0,
     "top_p": 0.95,
     "max_tokens": 16384,
     "defaults": {}
   }
   ```

3. Include every model file in `sha256`. Record all other effective generation settings in `defaults`.
   The snapshot retains these defaults. The request uses the deployment defaults for those settings.
4. Verify that the server maps `high` to 75/100 and counts reasoning and final tokens together.
   Verify that it separates reasoning from final content and logs `X-Request-Id`.
   Disable tools, external aids and automatic retries.
5. Export `OPENAI_COMPATIBLE_API_BASE` and `OPENAI_COMPATIBLE_API_KEY` from your trusted local file.
   The command appends `/chat/completions` to the base URL.
6. Only after verification, start the run.

   ```sh
   . ./.env
   python3 -m cryptic_bench.deepseek /private/frozen.json /private/setup.json --verified
   ```

The command uses the same private directory structure as the sample.
Without `--resume`, each invocation starts a new run. No separate time limit applies.
The run sends up to 8 requests at the same time. To change this, add `--concurrency N` with a value from 1 to 9.
The shared GPU node allows fewer than 10 concurrent requests.

### Resume an interrupted run

1. Find the run ID in the private `runs/` directory. In `requests/`, find each record without `end_time`.
   An interruption can leave up to the concurrency limit of these records.
2. Find each `request_id` in the GPU logs. Wait for each request to finish.
3. Export one final event per request to a private JSON Lines file. Use the matching format below.

```jsonl
{"request_id":"a","response":{"choices":[{"message":{"content":"CAT"},"finish_reason":"stop"}],"usage":{"completion_tokens":1}}}
{"request_id":"b","failure":"not_generated","token_count":0}
{"request_id":"c","failure":"generated","token_count":12}
{"request_id":"d","failure":"unknown","token_count":null}
```

Use the actual request ID and the original chat completion for a response.
Only use `not_generated` with GPU evidence of zero generated tokens.
For a failed request with an unknown generation status, use `unknown`.
For an unknown token count, use `null`. A missing log entry leaves the request pending.

Verify the GPU setup again. Use the original code revision, setup and frozen set.
If any value differs, restore it or start a separate run.

```sh
python3 -m cryptic_bench.deepseek /private/frozen.json /private/setup.json --verified \
  --resume "$run_id" --gpu-log /private/gpu.jsonl
```

The command scores a recovered response once. Only a proven zero-token failure permits a retry.
Other failures score zero. If the log proves a zero-token failure, the command saves the proof and pauses.
Check the GPU, then resume again to retry the failed clues. If no request is pending, omit `--gpu-log`.

## Assign techniques

After approval of the frozen set, assign a technique list to each clue.
Sign in to Claude Code first. The labeller uses `claude -p` with your subscription.

```sh
python3 -m cryptic_bench.techniques --month YYYY-MM
```

The command reads the Fifteensquared post for each puzzle. It obeys `robots.txt`. It waits for the crawl delay or 20 seconds between requests, whichever is longer.
It saves each post in the private `fifteensquared/` directory beside `frozen.json`.
A second run uses the saved posts. It searches again for puzzles without a post.

The command writes the private file `techniques.json` beside `frozen.json`.
To use a different Claude model, add `--labeller-model MODEL`. To skip the labeller, add `--no-labeller`.
Before the first use of a labeller model, the command compares it with Fifteensquared on 100 clues.
The result goes to `labeller-calibration.json` in the private data directory.

Exit code 1 means that `pending` or `flagged` lists clues.
A pending clue has no Fifteensquared parse and no labeller result. Run the command again with the labeller.

For each flagged clue, compare `sources` with the clue and answer.
Set `override` to the correct list of techniques. Use only names from the list below.
Then run the command again. A change in the sources clears the override.

`anagram`, `charade`, `container`, `deletion`, `reversal`, `hidden word`, `homophone`, `initial letters`, `alternate letters`, `double definition`, `cryptic definition`, `&lit`, `spoonerism`, `other`

To add the technique table to the report, supply the file.

```sh
python3 -m cryptic_bench.report "$run_directory" --techniques /private/techniques.json
```

The command writes the private file `regression.json` beside `techniques.json`.
It gives the logistic regression coefficients for each complete run.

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
