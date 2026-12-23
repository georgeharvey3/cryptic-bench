# Save each request before submission

Accepted for [issue #18](https://github.com/georgeharvey3/cryptic-bench/issues/18).

The first generated token starts an attempt. A lost connection can hide a completed attempt.
An automatic retry can give the model a second attempt on the same clue.

Before each submission, save a private record with a unique request ID.
Send that ID to the GPU. Link each retry to the previous request.
Keep the snapshot and earlier records. Allow only one process to run against the snapshot at a time.

Before resumption, compare the setup, code revision, month, ordered clues, answer key and prompts with the snapshot.
If any value differs, restore the original values or start a separate run.

Use the request ID to find one final event in the GPU log.
If the log contains a response, score it once. Skip each clue that already has a score.
If generation started or its status is unknown, score a failed request as zero. Keep unknown token counts null.

If the log proves that generation never started, save the proof and leave the request unscored.
Only this failure permits a retry.

## Concurrent requests

Updated for [issue #30](https://github.com/georgeharvey3/cryptic-bench/issues/30).
A run sends up to 9 requests at the same time. The default is 8. The owner of the shared GPU node allows fewer than 10.

Each request still has its own record, saved before submission. An interruption can leave several requests without an end time.
Before it sends new requests, a resumed run recovers each of them from the GPU log.

If the log proves a zero-token failure, the run saves the proof and pauses. It sends no new request.
The operator checks the GPU, then resumes again. Only that resumption retries the failed clues.
This rule replaces the earlier pause after two consecutive zero-token failures on one clue.
It prevents repeated submissions during an outage, even with several requests in flight.
