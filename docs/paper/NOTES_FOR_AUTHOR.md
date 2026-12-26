# Notes for the author

The paper is a complete draft as of v0.4.2. The eight out-of-date sentences that this file used to
list were corrected on 2026-12-26, and Related Work, the Conclusion and the References were written.

- **Build the PDF:** `scripts/build_paper.sh` writes `docs/paper/build/paper.pdf`.
- **Check the numbers:** `python docs/paper/verify_paper.py`. It also checks that every citation is
  listed, linked and numbered in order, and that the figure labels match `results.json`.

## Rules the checker enforces

- The Abstract, §1, §7 and §9 must contain the phrase "residual call sites".
- A sentence with a count in the Abstract, or any figure in §3, §4, §7, §8 or §9, needs a
  `<!-- SOURCE: -->` pointer below it.
- The Abstract and §1 may not use "completely", "absolutely", "merely" or "significantly".

## Before submitting to arXiv (cs.SE)

- Read the whole paper once as its author; the text must say what you would say.
- Choose the licence, create the account, and get an endorsement if arXiv asks for one.
- For a workshop, cut the text to the page limit; the 55-row Table 4 can move to an appendix.
