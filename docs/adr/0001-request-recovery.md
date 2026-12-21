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

After a second consecutive failure with zero tokens, pause for the operator to check the GPU.
This limit prevents repeated submissions during an outage.
