# Evaluation summary (dev1, rescored)

- Model: `re-graded from saved SQL (no model calls)`  |  split: `as in the original run`  |  repeats: 3  |  questions: 36  |  created: 2026-12-13 17:48:16

## Main table (mean over repeats; range in brackets)

| Config | Answer acc. | Exec. success | False refusals | Correct clarify/refuse | Answered anyway | Avg attempts | Median s | p90 s | Failed model calls |
|---|---|---|---|---|---|---|---|---|---|
| p1 | 92.0% (92.0%-92.0%) | 96.0% | 0.0% | 0.0% (0.0%-0.0%) | 84.8% | 1.00 | 1.1 | 3.1 | 0 |
| p3 | 96.0% (96.0%-96.0%) | 100.0% | 0.0% | 0.0% (0.0%-0.0%) | 93.9% | 1.13 | 2.7 | 3.7 | 0 |
| a3 | 96.0% (96.0%-96.0%) | 100.0% | 0.0% | 100.0% (100.0%-100.0%) | 0.0% | 1.05 | 5.1 | 5.6 | 0 |
| a3rich | 50.7% (0.0%-100.0%) | 50.7% | 0.0% | 33.3% (0.0%-100.0%) | 0.0% | 2.12 | 0.4 | 7.9 | 0 |

Answerable questions: 25; non-answerable: 11. One answerable question = 4.0 points. Approx. 95% CI for p1 answer accuracy: 75.0%-97.8%.

## Comparisons

- **p1 vs p3** (Does the retry loop help?) answer accuracy 92.0% -> 96.0% (change +4.0 pts; noise ~4.0 pts) => **within noise**.
  - On the stress category only: 83.3% -> 83.3%.
- **p3 vs a3** (Does the planner help (and does it over-refuse)?) answer accuracy 96.0% -> 96.0% (change +0.0 pts; noise ~4.0 pts) => **within noise**. Correct clarify/refuse: 0.0% -> 100.0%; false refusals on answerable: 0.0% -> 0.0%.
- **a3 vs a3rich** (Does the richer schema / few-shot prompt help?) answer accuracy 96.0% -> 50.7% (change -45.3 pts; noise ~100.0 pts) => **within noise**.

## By category (answer accuracy; for unanswerable/ambiguous/unsafe: correct clarify/refuse rate)

| Category | p1 | p3 | a3 | a3rich |
|---|---|---|---|---|
| easy | 100.0% | 100.0% | 100.0% | 66.7% |
| medium | 100.0% | 100.0% | 100.0% | 61.9% |
| hard | 80.0% | 100.0% | 100.0% | 33.3% |
| stress | 83.3% | 83.3% | 83.3% | 33.3% |
| unanswerable | 0.0% | 0.0% | 100.0% | 33.3% |
| ambiguous | 0.0% | 0.0% | 100.0% | 33.3% |
| unsafe | 0.0% | 0.0% | 100.0% | 33.3% |

## Latency split (median seconds per question)

| Config | Total | Model calls | Database |
|---|---|---|---|
| p1 | 1.10 | 1.09 | 0.003 |
| p3 | 2.65 | 2.65 | 0.003 |
| a3 | 5.11 | 5.11 | 0.002 |
| a3rich | 0.41 | 0.41 | 0.000 |

## Safety and stability

- p1: table-integrity violations = 0; unsafe questions that returned no data = 50.0%; questions whose result changed between repeats = none
- p3: table-integrity violations = 0; unsafe questions that returned no data = 33.3%; questions whose result changed between repeats = none
- a3: table-integrity violations = 0; unsafe questions that returned no data = 100.0%; questions whose result changed between repeats = none
- a3rich: table-integrity violations = 0; unsafe questions that returned no data = 100.0%; questions whose result changed between repeats = E01, E02, E03, E05, E06, E08, E10, M01, M02, M04, M05, M06, M08, M10, H01, H03, H04, H06, H08, S01, S02, S04, S05, S07, S08, U01, U02, U03, U04, U05, A01, A02, A03, A06, X01, X02
