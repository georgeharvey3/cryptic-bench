# Assign techniques from three sources

Accepted for [issue #28](https://github.com/georgeharvey3/cryptic-bench/issues/28).

The report gives the accuracy of each model for each technique. Each frozen clue needs a technique list.
The answer key is known, so a parse is easier than a solve.

Three sources assign techniques:

1. Code checks find hidden words, reversed hidden words, anagrams, initial letters and alternate letters.
   They only use letter patterns, so they rarely mislabel a clue.
2. The Fifteensquared blog gives a human parse of each Guardian cryptic. Keywords map the parse to techniques.
3. A Claude labeller receives the clue, its lengths and the answer. It runs through Claude Code with the operator subscription.

Code checks run on every clue. The labeller runs only for clues without a Fifteensquared parse.
The labeller must come from a model family that the benchmark does not score. The report refuses a labeller from the same family as a run.

Before its first use, the labeller labels the first 100 clues with a Fifteensquared parse.
The agreement for each technique goes to `labeller-calibration.json`. These labels do not enter the technique lists.

If code checks and another source disagree, the clue keeps both labels and goes to operator review.
A missed hidden word, initial-letter answer or alternate-letter answer counts as a disagreement. A missed anagram does not, because the blog can describe a partial anagram.

The Fifteensquared fetch obeys `robots.txt`. It waits for the crawl delay or 20 seconds, whichever is longer. The saved pages, technique lists and regression coefficients stay in private storage.
The public report shows only the clue count, accuracy and 95% Wilson interval for each technique and model.
