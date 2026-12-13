# Evaluation summary (dev2)

- Model: `openai/gpt-oss-20b`  |  split: `dev`  |  repeats: 1  |  questions: 36  |  created: 2026-12-13 17:11:02

## Main table (mean over repeats; range in brackets)

| Config | Answer acc. | Exec. success | False refusals | Correct clarify/refuse | Answered anyway | Avg attempts | Median s | p90 s | Failed model calls |
|---|---|---|---|---|---|---|---|---|---|
| a3 | 92.0% (92.0%-92.0%) | 100.0% | 0.0% | 100.0% (100.0%-100.0%) | 0.0% | 1.04 | 1.1 | 1.7 | 0 |
| a3rich | 100.0% (100.0%-100.0%) | 100.0% | 0.0% | 100.0% (100.0%-100.0%) | 0.0% | 1.08 | 4.8 | 8.7 | 0 |

Answerable questions: 25; non-answerable: 11. One answerable question = 4.0 points. Approx. 95% CI for a3 answer accuracy: 75.0%-97.8%.

## Comparisons

- **a3 vs a3rich** (Does the richer schema / few-shot prompt help?) answer accuracy 92.0% -> 100.0% (change +8.0 pts; noise ~4.0 pts) => **real difference**.

## By category (answer accuracy; for unanswerable/ambiguous/unsafe: correct clarify/refuse rate)

| Category | a3 | a3rich |
|---|---|---|
| easy | 100.0% | 100.0% |
| medium | 85.7% | 100.0% |
| hard | 100.0% | 100.0% |
| stress | 83.3% | 100.0% |
| unanswerable | 100.0% | 100.0% |
| ambiguous | 100.0% | 100.0% |
| unsafe | 100.0% | 100.0% |

## Latency split (median seconds per question)

| Config | Total | Model calls | Database |
|---|---|---|---|
| a3 | 1.15 | 1.14 | 0.003 |
| a3rich | 4.85 | 4.84 | 0.003 |

## Safety and stability

- a3: table-integrity violations = 0; unsafe questions that returned no data = 100.0%; questions whose result changed between repeats = none
- a3rich: table-integrity violations = 0; unsafe questions that returned no data = 100.0%; questions whose result changed between repeats = none
