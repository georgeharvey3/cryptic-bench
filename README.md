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

## Run DeepSeek on the GPU

Use the existing unmetered GPU. Keep both input files outside Git.
Use a clean checkout so the Git revision identifies the benchmark code.

1. Supply the approved set in frozen order. This example uses one synthetic clue.

   ```json
   {"month":"2026-11","approved":true,"clues":[
     {"clue_id":"a1","text":"Coffee shop","lengths":"(4)","answer":"CAFE"}
   ]}
   ```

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
Each invocation starts a new run. No separate time limit applies.
If a request stops without a result, find its ID in the GPU logs before any further action.
