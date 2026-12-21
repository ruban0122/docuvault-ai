# Evaluation results (2026-12-12 01:13)

Settings: `by=tokens chunk=220 overlap=40 k=5 min_score=0.2`. Questions run: 20 of 20.

| Metric | Result |
|---|---|
| Retrieval hit rate (right page among chunks sent to Gemini) | 100% (16/16) |
| Evidence hit rate (a chunk sent to Gemini contains the answer) | 100% (16/16) |
| Mean reciprocal rank (1.0 = right page always first) | 0.97 |
| Median retrieval time | 8 ms |
| Answer correct (answerable questions) | 94% (15/16) |
| Citation correct (cites the right page) | 94% (15/16) |
| Correctly refused (not in the handbook) | 100% (4/4) |
| Median answer time (Gemini, incl. backup models) | 1.4 s |

## Misses

- **q02** What are the normal office hours? (expected page 3)
  - retrieved (page, score): [(3, 0.507), (3, 0.488), (5, 0.286), (5, 0.267), (2, 0.26)]
  - answer: I couldn't find enough information in your documents to answer that.
  - model's raw reply: 'Normal office hours are Monday to Friday, from 9:00 a.m. to 6:00 p.m., with an unpaid lunch break from 1:00 p.m. to 2:00 p.m.'
