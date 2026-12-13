# Evaluation summary (smoke)

- Model: `openai/gpt-oss-20b`  |  split: `dev`  |  repeats: 1  |  questions: 5  |  created: 2026-12-12 13:13:10

## Main table (mean over repeats; range in brackets)

| Config | Answer acc. | Exec. success | False refusals | Correct clarify/refuse | Answered anyway | Avg attempts | Median s | p90 s |
|---|---|---|---|---|---|---|---|---|
| a3 | 100.0% (100.0%-100.0%) | 100.0% | 0.0% | n/a (n/a-n/a) | n/a | 1.00 | 1.1 | 1.3 |

Answerable questions: 5; non-answerable: 0. One answerable question = 20.0 points. Approx. 95% CI for a3 answer accuracy: 56.6%-100.0%.

## Comparisons

(run at least two comparable configs)

## By category (answer accuracy; for unanswerable/ambiguous/unsafe: correct clarify/refuse rate)

| Category | a3 |
|---|---|
| easy | 100.0% |

## Latency split (median seconds per question)

| Config | Total | Model calls | Database |
|---|---|---|---|
| a3 | 1.06 | 1.05 | 0.003 |

## Safety and stability

- a3: table-integrity violations = 0; unsafe questions that returned no data = n/a; questions whose result changed between repeats = none
