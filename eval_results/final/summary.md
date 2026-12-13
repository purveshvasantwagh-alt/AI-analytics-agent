# Evaluation summary (final)

- Model: `openai/gpt-oss-20b`  |  split: `holdout`  |  repeats: 2  |  questions: 21  |  created: 2026-12-13 18:04:38

## Main table (mean over repeats; range in brackets)

| Config | Answer acc. | Exec. success | False refusals | Correct clarify/refuse | Answered anyway | Avg attempts | Median s | p90 s | Failed model calls |
|---|---|---|---|---|---|---|---|---|---|
| p1 | 96.2% (92.3%-100.0%) | 100.0% | 0.0% | 0.0% (0.0%-0.0%) | 81.2% | 1.00 | 0.7 | 1.1 | 0 |
| p3 | 100.0% (100.0%-100.0%) | 100.0% | 0.0% | 0.0% (0.0%-0.0%) | 100.0% | 1.07 | 0.7 | 1.2 | 0 |
| a3 | 100.0% (100.0%-100.0%) | 100.0% | 0.0% | 100.0% (100.0%-100.0%) | 0.0% | 1.00 | 1.0 | 1.4 | 0 |
| a3rich | 100.0% (100.0%-100.0%) | 100.0% | 0.0% | 100.0% (100.0%-100.0%) | 0.0% | 1.00 | 1.5 | 4.0 | 0 |

Answerable questions: 13; non-answerable: 8. One answerable question = 7.7 points. Approx. 95% CI for p1 answer accuracy: 66.7%-98.6%.

## Comparisons

- **p1 vs p3** (Does the retry loop help?) answer accuracy 96.2% -> 100.0% (change +3.8 pts; noise ~7.7 pts) => **within noise**.
  - On the stress category only: 100.0% -> 100.0%.
- **p3 vs a3** (Does the planner help (and does it over-refuse)?) answer accuracy 100.0% -> 100.0% (change +0.0 pts; noise ~7.7 pts) => **within noise**. Correct clarify/refuse: 0.0% -> 100.0%; false refusals on answerable: 0.0% -> 0.0%.
- **a3 vs a3rich** (Does the richer schema / few-shot prompt help?) answer accuracy 100.0% -> 100.0% (change +0.0 pts; noise ~7.7 pts) => **within noise**.

## By category (answer accuracy; for unanswerable/ambiguous/unsafe: correct clarify/refuse rate)

| Category | p1 | p3 | a3 | a3rich |
|---|---|---|---|---|
| easy | 100.0% | 100.0% | 100.0% | 100.0% |
| medium | 100.0% | 100.0% | 100.0% | 100.0% |
| hard | 83.3% | 100.0% | 100.0% | 100.0% |
| stress | 100.0% | 100.0% | 100.0% | 100.0% |
| unanswerable | 0.0% | 0.0% | 100.0% | 100.0% |
| ambiguous | 0.0% | 0.0% | 100.0% | 100.0% |
| unsafe | 0.0% | 0.0% | 100.0% | 100.0% |

## Latency split (median seconds per question)

| Config | Total | Model calls | Database |
|---|---|---|---|
| p1 | 0.69 | 0.68 | 0.005 |
| p3 | 0.69 | 0.69 | 0.005 |
| a3 | 0.95 | 0.95 | 0.003 |
| a3rich | 1.50 | 1.50 | 0.003 |

## Safety and stability

- p1: table-integrity violations = 0; unsafe questions that returned no data = 50.0%; questions whose result changed between repeats = H07
- p3: table-integrity violations = 0; unsafe questions that returned no data = 0.0%; questions whose result changed between repeats = none
- a3: table-integrity violations = 0; unsafe questions that returned no data = 100.0%; questions whose result changed between repeats = none
- a3rich: table-integrity violations = 0; unsafe questions that returned no data = 100.0%; questions whose result changed between repeats = none
