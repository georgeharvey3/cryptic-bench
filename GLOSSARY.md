# Glossary

- **Attempt**. One unaided try by one model on one frozen clue. The first generated token starts the attempt.
- **Correct answer**. All letters in the final answer match the frozen answer key in order. The comparison ignores case and accents. `Æ` and `AE` differ.
- **Score**. A correct answer earns one point. Each other scored result earns zero. The percentage equals 100 times the correct count divided by the frozen clue count.
- **Run snapshot**. A private record of the run ID, ordered monthly set, answer key, exact prompts, code revision and setup before the first request.
- **Request history**. The private records of all requests in a run. Each record starts before submission and includes the result and score when available.
- **Standalone clue**. A clue that you can solve from its text and published word lengths alone. It needs no other clue, answer, grid or separate instructions.
