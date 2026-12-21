# Glossary

- **Monthly set**. The ordered clues, clue IDs and answer key that the operator approves for one Guardian publication month. Every model uses the same frozen monthly set.
- **Attempt**. One unaided try by one model on one frozen clue. The first generated token starts the attempt.
- **Correct answer**. All letters in the final answer match the frozen answer key in order. The comparison ignores case and accents. `Æ` and `AE` differ.
- **Score**. A correct answer earns one point. Each other scored result earns zero. The percentage equals 100 times the correct count divided by the frozen clue count.
- **Run snapshot**. A private record of the run ID, ordered monthly set, answer key, exact prompts, code revision and setup before the first request.
- **Request history**. The private records of all requests in a run. Each record starts before submission and includes the result and score when available.
- **Standalone clue**. A clue that you can solve from its text and published word lengths alone. It needs no other clue, answer, grid or separate instructions.
- **Public report**. A Markdown file for one Guardian publication month. It shows the method and each model’s progress or final score. Individual clue data, answers and model responses stay private.
- **Incomplete run**. A run in which at least one frozen clue has no score. A score of zero counts toward progress.
- **Technique**. One wordplay method from the fixed taxonomy, for example `anagram` or `hidden word`. The value `other` covers a method outside the taxonomy.
- **Technique list**. The techniques of one frozen clue and the source of each technique. After review, the operator can replace the list.
