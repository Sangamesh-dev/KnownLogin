# Evaluation plan

> **Note, added 27 December 2026.** "Real takeover labels" below means takeovers that are **labelled** in a synthesized research dataset. "Week 1" to "week 5" are names of stages. Nothing else in this file was changed.

Written in week 1, before any feature or rule result existed. **Neither evaluation has been run.** This file fixes how they will be run.

## Rules for both evaluations
1. **No real labels in development.** No method may learn from, or be tuned on, real takeover labels from any period. They are used once, to score a finished method.
2. **Lock first.** Before either evaluation runs, commit all settings: features, rules, weights, model type and parameters, any simulated training attacks, random seeds, the threshold method and the scoring code. The results must name that commit. After that, nothing changes.
3. **Same challenge limit for every method.** The threshold is the lowest one that challenges at most 5% of successful logins in the fitting data. The rate actually reached on the evaluated logins is always reported too, overall and for logins with history.
4. **Count every takeover.** Results always show "caught X of N" twice, side by side: for successful takeovers with earlier history, and for **all** successful takeovers. The first number is never shown alone.
5. **Always show uncertainty.** Every "caught X of N" comes with its 95% Wilson interval.
6. **Data ends on 30 November 2020.** Nothing from 1 December 2020 onwards is used for anything.

"With earlier history" means the user had at least one successful login strictly before the takeover.

## Evaluation 1: the main result
The frozen test period in `configs/split.json`: 12 October 2020 13:09:43.204 to 30 November 2020.

- With earlier history: N = **11**
- All successful takeovers: N = **16**, including 5 without history

Anything fitted, including the threshold, uses the train period only. It runs once.

## Evaluation 2: walk-forward (supporting evidence)
For each month in the table, fit only on data before that month starts, set the threshold on that same earlier data, then score that month. Settings are the same for every month; only the fitted values change.

| Month (2020) | Fit and threshold use data before | N with history | N all successful |
|---|---|---|---|
| June | 1 June | 10 | 16 |
| July | 1 July | 7 | 10 |
| August | 1 August | 13 | 17 |
| September | 1 September | 13 | 16 |
| October | 1 October | 12 | 14 |
| November | 1 November | 5 | 8 |
| **Pooled** | | **60** | **81** |

The headline is the pooled "caught X of N" for both columns. Monthly counts are shown but are too small to interpret alone. **These months will not be changed later.** The counts were already known when they were chosen.

## The two evaluations are not independent
They overlap. All 16 test-period takeovers also fall in the October and November months of evaluation 2. If both look good, that is not two separate confirmations. If they disagree, evaluation 1 stays the main result.

## What these numbers can and cannot show
**11 takeovers are too few to prove that ML beats the rules.** For example, catching 6 of 11 gives an interval of 28% to 79%, and even 11 of 11 gives 74% to 100%.

Any claim that one method beats another must therefore state how many takeovers each one caught, out of how many, with the interval for each. A higher percentage alone is not enough.
