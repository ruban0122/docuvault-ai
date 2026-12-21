# Evaluation results (2026-12-12 01:13)

Settings: `by=sentence chunk=220 overlap=40 k=5 min_score=0.2`. Questions run: 20 of 20.

| Metric | Result |
|---|---|
| Retrieval hit rate (right page among chunks sent to Gemini) | 100% (16/16) |
| Evidence hit rate (a chunk sent to Gemini contains the answer) | 100% (16/16) |
| Mean reciprocal rank (1.0 = right page always first) | 0.97 |
| Median retrieval time | 8 ms |
| Answer correct (answerable questions) | 100% (16/16) |
| Citation correct (cites the right page) | 100% (16/16) |
| Correctly refused (not in the handbook) | 100% (4/4) |
| Median answer time (Gemini, incl. backup models) | 2.1 s |

## Misses

None.
