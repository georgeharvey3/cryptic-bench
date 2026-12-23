# Guardian standard Cryptic · {month}

| Model | Result |
| --- | --- |
{rows}

> Each score covers one unaided attempt per clue. Months differ in difficulty. Prior exposure to published clues is unknown.

{techniques}## Monthly set

The original Guardian publication date in Europe/London determines the month.
The set includes all independent clues from the standard Cryptic series.

- Exclude clues that need another clue, another answer, the grid or separate instructions.
  Keep independent clues that other clues reference.
- For split answers, count only the lead clue. Join entries in Guardian order and use all published word lengths.
- Check entry lengths and full answers against the standard and accessible pages. Fix extraction errors.
  If an answer or length is missing or inconsistent in the source, exclude that clue.
- For duplicates, compare clue text and lengths across the month. Ignore extra whitespace.
  If answers agree, keep the earliest copy. If answers conflict, exclude all copies.
  Count different clues with the same answer separately.

Before the first attempt, the operator checks puzzle pages, instructions and Guardian corrections again.
The operator applies corrections and checks affected clues again.
After approval, all models use the same frozen set and answer key. Later corrections stay separate.

## Model settings

{settings}

The token limit covers reasoning and the final answer together.

## Messages

Each clue starts a fresh conversation with only these two messages.
The model receives no examples, history, puzzle metadata, tools, dictionaries, web access, crossing letters or feedback.

### System message

```text
{system}
```

### User message

```text
{{clue}} {{lengths}}
```

The published lengths include parentheses and appear once after the clue.

## Attempts and failures

The first generated token starts the only attempt.
After an interruption, the operator recovers any result from the GPU logs and scores it once.
Only proof of zero generated tokens permits a retry. That failed request has no score.
A proven zero-token failure pauses the run until the operator checks the GPU.

If generation started or the generation status is unknown, a failed request scores zero.
Refusals, empty answers and token limits without a final answer also score zero.

## Scoring

Compare all letters in the entire final answer with the frozen answer key in order.
Ignore case, accents and nonletters. Æ and AE differ.
Exclude reasoning and never select one guess from several.

An exact match earns one point. Every other scored result earns zero.
Each frozen clue counts once. Zeros count toward progress.
After all clues have scores, the percentage equals 100 × correct answers / frozen clues.
